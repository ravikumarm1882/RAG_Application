import time
from threading import Event
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from docx import Document
from rag_training import RAGPipeline
from rag_training.pipeline import read_document

try:
    from fastapi.testclient import TestClient
    from rag_training.api import create_app
except ImportError as exc:
    if exc.name not in ("fastapi", "httpx"):
        raise
    raise unittest.SkipTest("Install api and test extras.") from exc


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("rag_training.model_management.POLICY",
                                Path(self.enterContext(TemporaryDirectory())) / "policy.json"))
        self.configure()

    def configure(self, **limits):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "docs"
        self.rag = RAGPipeline(Path(temp.name) / "index", embedder=lambda _: [1., 0.],
                               embedding_model="fixture")
        with (patch.dict(os.environ, {"RAG_DOCS_DIR": str(self.root), **limits}, clear=True),
              patch("rag_training.api.load_dotenv"),
              patch("rag_training.api.RAGPipeline", return_value=self.rag)):
            app = create_app()
        self.client = TestClient(app, client=("127.0.0.1", 5555), base_url="http://localhost")
        self.addCleanup(self.client.close)

    def listing(self):
        return self.client.get("/v1/documents").json()

    def test_initial_listing_and_fast_home_count(self):
        self.root.mkdir(exist_ok=True)
        (self.root / "notes.txt").write_text("sample")
        with patch.object(self.rag.store, "snapshot", side_effect=AssertionError("index read")):
            self.assertEqual(self.client.get("/v1/documents?count_only=true").json(), {"count": 1})
        initial = self.client.get("/v1/documents?initial=true").json()
        self.assertEqual(initial.pop("job"), {})
        self.assertEqual(initial, self.listing())

    def finish(self, response):
        if response.status_code != 202:
            return response.status_code, response.json()
        for _ in range(250):
            job = self.client.get("/v1/documents/job").json()
            self.assertEqual(job["id"], response.json()["id"])
            if job["state"] == "failed":
                return job["code"], job
            if job["state"] == "complete":
                self.assertEqual(job["percent"], 100)
                return 200, job["stats"]
            time.sleep(.02)
        self.fail("Job did not finish")

    def change(self, action, **values):
        body = {"action": action, "revision": self.listing()["revision"], **values}
        return self.finish(self.client.post("/v1/documents", json=body))

    def send_files(self, files):
        return self.client.post("/v1/documents/upload", params={"revision": self.listing()["revision"]},
                                headers={"X-Document-Upload": "1"},
                                files=[("files", (name, data)) for name, data in files.items()])

    def upload(self, files):
        return self.finish(self.send_files(files))

    def test_paged_inventory(self):
        self.upload({"a.txt":b"sample one","b.txt":b"sample two"})
        for offset,name in enumerate(["a.txt","b.txt"]):
            r=self.client.get(f"/v1/documents?page_size=1&offset={offset}").json()
            self.assertEqual(r["total"],2)
            self.assertEqual([d["name"] for d in r["documents"]],[name])
        self.assertEqual(self.client.get("/v1/documents?page_size=101").status_code,422)

    def test_listing_cache_generation_and_search(self):
        self.assertEqual(self.upload({"notes.txt": b"January report."})[0], 200)
        store = self.rag.store
        with patch.object(store, "snapshot", wraps=store.snapshot) as read:
            first = self.listing()
            self.assertEqual(first, self.listing())
            with patch("rag_training.catalog.describe", side_effect=AssertionError("version scan")):
                compact = self.client.get("/v1/documents?compact=true").json()
                self.assertEqual(compact["documents"][0]["summary"], "")
                self.assertEqual(compact["documents"][0]["chunks"], 1)
            self.assertEqual(read.call_count, 1)
            self.assertEqual(len(self.client.get("/v1/documents?search=January").json()["documents"]), 1)
            self.assertEqual(read.call_count, 2)
        self.assertEqual(self.upload({"notes.txt": b"February report."})[0], 200)
        second = self.listing()
        self.assertIn("February", second["documents"][0]["summary"])
        self.assertNotIn("January", second["documents"][0]["summary"])

    def test_matrix_scope_and_conflicts(self):
        docs = {"a.txt": b"Leave: 10 days\nOffice: North\nTravel: Allowed",
                "b.txt": b"Leave: 20 days\nTravel: Not allowed",
                "other.txt": b"Private: Secret"}
        self.assertEqual(self.upload(docs)[0], 200)
        names = ["a.txt", "b.txt"]
        result = self.analyze("matrix", *names)
        self.assertEqual(result.status_code, 200, result.text)
        data = result.json()
        self.assertEqual(data["columns"], names)
        self.assertNotIn("Secret", result.text)
        rows = {r["topic"]: r for r in data["rows"]}
        self.assertEqual(rows["Office"]["cells"][1], [])
        for row in rows.values():
            for name, cell in zip(names, row["cells"]):
                for ref in cell:
                    self.assertEqual(ref["file"], name)
                    self.assertEqual(docs[name].decode().splitlines()[ref["start"]-1], ref["quote"])
        self.assertEqual(len(self.analyze("conflicts", *names).json()["rows"]), 2)
        self.assertEqual(len(self.analyze("matrix", *names, topic="leave").json()["rows"]), 1)
        for selection in (names[:1], names*2, ["../a.txt", "b.txt"]):
            self.assertEqual(self.analyze("matrix", *selection).status_code, 422)
        (self.root / "a.txt").write_text("Updated")
        self.assertEqual(self.analyze("matrix", *names).status_code, 409)

    def test_version_review_is_read_only(self):
        for text in [b"Leave: 18 days\nTravel: Allowed", b"Leave: 21 days\nBonus: 150"]:
            self.assertEqual(self.upload({"policy.txt": text})[0], 200)
        before = self.listing()
        version = before["documents"][0]["versions"][0]["id"]
        data = self.analyze("changes", "policy.txt", version=version)
        self.assertEqual(data.status_code, 200, data.text)
        rows = data.json()["rows"]
        self.assertEqual({r["topic"]: r["status"] for r in rows},
                         {"Leave": "Modified", "Travel": "Removed", "Bonus": "Added"})
        self.assertNotEqual(rows[0]["cells"][0][0]["source_hash"], rows[0]["cells"][1][0]["source_hash"])
        self.assertEqual(self.listing()["revision"], before["revision"])
        self.assertEqual(self.analyze("changes", "policy.txt", version="../bad").status_code, 404)
        self.assertEqual(self.analyze("changes", "policy.txt").status_code, 422)

    def test_configurable_limits(self):
        self.assertEqual(self.listing()["limits"], {"file": 50 << 20, "batch": 200 << 20, "files": 50})
        self.configure(MAX_FILE_SIZE_MB="1", MAX_UPLOAD_SIZE_MB="1", MAX_UPLOAD_FILES="2")
        self.assertEqual(self.upload({"a.txt": b"x" * 1048577})[0], 413)
        self.assertEqual(self.upload({"a.txt": b"x" * 600000, "b.txt": b"y" * 600000})[0], 413)
        self.assertEqual(self.upload({"a.txt": b"a", "b.txt": b"b", "c.txt": b"c"})[0], 400)
        self.assertEqual(list(self.root.iterdir()), [])
        with self.assertRaisesRegex(ValueError, "MAX_FILE_SIZE_MB"):
            self.configure(MAX_FILE_SIZE_MB="0")

    def test_background_publication(self):
        self.assertEqual(self.upload({"a.txt": b"original"})[0], 200)
        writing, release = Event(), Event()
        write = self.rag.store._write_database

        def pause(*args):
            writing.set()
            release.wait(10)
            write(*args)

        with patch.object(self.rag.store, "_write_database", side_effect=pause):
            response = self.send_files({"a.txt": b"replacement"})
            try:
                self.assertEqual(response.status_code, 202)
                self.assertTrue(writing.wait(3))
                self.assertEqual(self.client.get("/v1/documents/job").json()["percent"], 95)
                body = {"question": "original", "mode": "bm25"}
                self.assertEqual(self.client.post("/v1/retrieve", json=body).json()[0]["text"], "original")
                self.assertEqual(self.client.post("/v1/documents",
                                 json={"action": "index", "revision": ""}).status_code, 409)
            finally:
                release.set()
                self.assertEqual(self.finish(response)[0], 200)
        self.assertEqual(self.rag.retrieve("replacement", mode="bm25")[0]["text"], "replacement")

    @patch.dict(os.environ, DOCGEMS_DOCUMENT_KEYS="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    def test_restore_with_new_active_key(self):
        import base64
        from rag_training.document_crypto import MAGIC, keys
        self.assertEqual(self.upload({"a.txt": b"first"})[0], 200)
        replacement = "A.txt" if Path("A.txt") == Path("a.txt") else "a.txt"
        self.assertEqual(self.upload({replacement: b"second"})[0], 200)
        self.assertEqual(read_document(self.root / "a.txt"), "second")
        row = self.listing()["documents"][0]
        new = base64.b64encode(os.urandom(32)).decode()
        os.environ["DOCGEMS_DOCUMENT_KEYS"] = new + "," + os.environ["DOCGEMS_DOCUMENT_KEYS"]
        self.assertEqual(self.change("restore", name="a.txt", version=row["versions"][0]["id"])[0], 200)
        self.assertTrue((self.root / "a.txt").read_bytes().startswith(MAGIC + next(iter(keys()))))
        self.assertEqual(read_document(self.root / "a.txt"), "first")

    @patch.dict(os.environ, DOCGEMS_DOCUMENT_KEYS="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    def test_encrypted_upload_and_restore(self):
        self.test_catalog_and_versions()
        self.assertNotIn(b"Alpha report", (self.root / "a.txt").read_bytes())
        self.assertEqual(self.listing()["documents"][0]["size"], len(b"Alpha report"))
        with patch.dict(os.environ, clear=True):
            self.assertEqual(self.upload({"other.txt": b"private"})[0], 503)
        self.assertFalse((self.root / "other.txt").exists())

    def test_catalog_and_versions(self):
        base = "/v1/documents"
        self.assertEqual(self.upload({"a.txt": b"Alpha report"})[0], 200)
        self.assertEqual(self.upload({"other.txt": b"Alpha report"})[0], 409)
        self.assertEqual(self.upload({"b.txt": b"beta", "c.txt": b"beta"})[0], 409)
        meta = dict(name="a.txt", folder="Finance/2026", category="Plan", tags="Mercury, sales")
        self.assertEqual(self.client.post(base+"/labels", json=meta).status_code, 200)
        for word in ("2026", "mercury", "plan", "REPORT"):
            rows = self.client.get(base, params={"search": word}).json()["documents"]
            self.assertEqual([row["name"] for row in rows], ["a.txt"])
        self.assertEqual(self.client.get(base+"/preview", params={"name": "../a.txt"}).status_code, 404)
        old = self.rag.retrieve("Alpha", mode="bm25")[0]["source_hash"]
        self.assertEqual(self.upload({"a.txt": b"Updated text"})[0], 200)
        row = self.listing()["documents"][0]
        self.assertEqual(row["labels"]["folder"], "Finance/2026")
        self.assertEqual(self.client.get(base+"/preview", params={
            "name": "a.txt", "source_hash": old}).json()["text"], "Alpha report")
        self.assertEqual(self.change("restore", name="a.txt", version="../fake")[0], 404)
        self.assertEqual(self.change("restore", name="a.txt", version=row["versions"][0]["id"])[0], 200)
        self.assertEqual(self.rag.retrieve("Alpha", mode="bm25")[0]["text"], "Alpha report")
        self.assertEqual(self.rag.retrieve("Updated", mode="bm25"), [])

    def test_history_limit_and_cleanup(self):
        self.upload({"keep.txt": b"keep"})
        for n in range(7):
            self.assertEqual(self.upload({"a.txt": f"edition {n}".encode()})[0], 200)
        versions = self.listing()["documents"][0]["versions"]
        self.assertEqual(len(versions), 5)
        preview = self.client.get("/v1/documents/preview", params={"name": "a.txt", "version": versions[0]["id"]})
        self.assertEqual(preview.json()["text"], "edition 5")
        self.assertEqual(self.change("delete", name="a.txt")[0], 200)
        self.assertFalse(list(self.root.rglob("*.version")))

    def test_scoped_search(self):
        self.assertEqual(self.upload({"a.txt": b"Policy Clover", "b.txt": b"Policy Orchid"})[0], 200)
        for mode in ("bm25", "dense", "hybrid", "fallback"):
            for name in ("a.txt", "b.txt", "a.txt"):
                result = self.client.post("/v1/retrieve", json={"question": "Policy", "mode": mode,
                                                                "files": [name]})
                self.assertEqual([r["file"] for r in result.json()], [name])
        self.assertEqual(self.client.post("/v1/retrieve", json={"question": "Policy", "files": []}).status_code, 422)
        with patch.object(self.rag, "generator", return_value={"claims": []}) as generator:
            self.client.post("/v1/ask", json={"question": "Policy", "files": ["b.txt"], "mode": "hybrid"})
            self.assertEqual([p["file"] for p in generator.call_args.args[1]], ["b.txt"])

    @patch.dict(os.environ, DOCGEMS_DOCUMENT_KEYS="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    def test_scanned_pdf(self):
        from PIL import Image
        from io import BytesIO
        stream = BytesIO()
        Image.new("RGB", (100, 100), "white").save(stream, "PDF")
        with patch("rag_training.pipeline.recognize", return_value="Mercury 2040") as ocr:
            self.assertEqual(self.upload({"scan.pdf": stream.getvalue()})[0], 200)
            self.assertEqual(self.change("index")[0], 200)
            ocr.assert_called_once()
        hit = self.rag.retrieve("Mercury", mode="bm25")[0]
        self.assertEqual(hit["page"], 1)
        response = self.client.get("/v1/documents/preview", params={"name": hit["file"], "page": hit["page"],
                                                                      "source_hash": hit["source_hash"]})
        self.assertEqual(response.json()["pages"], 1)
        self.assertTrue(response.json()["image"].startswith("iVBOR"))

    def test_lifecycle(self):
        self.assertIsNone(self.listing()["indexed"])
        self.assertEqual(self.upload({"a.md": b"alpha", "b.txt": b"beta"})[1]["embedded"], 2)
        self.assertEqual(self.listing()["chunks"], 2)
        self.assertTrue(self.change("index")[1]["unchanged"])
        self.assertEqual(self.upload({"a.md": b"gamma"})[1]["reused"], 1)
        self.assertEqual(self.change("delete", name="b.txt")[0], 200)
        self.assertEqual(self.rag.retrieve("gamma", mode="bm25")[0]["text"], "gamma")
        self.assertFalse(self.rag.retrieve("alpha", mode="bm25"))
        self.assertEqual(self.change("delete", name="a.md")[0], 409)
        self.assertTrue((self.root / "a.md").exists())

    def test_rollback_and_stale_changes(self):
        self.upload({"a.txt": b"original"})
        with patch.object(self.rag, "_embed", side_effect=RuntimeError("offline")):
            self.assertEqual(self.upload({"a.txt": b"changed", "b.txt": b"extra"})[0], 503)
        self.assertEqual((self.root / "a.txt").read_bytes(), b"original")
        self.assertFalse((self.root / "b.txt").exists())
        old = self.listing()["revision"]
        (self.root / "c.txt").write_text("external")
        self.assertNotEqual(self.client.get("/v1/documents?check=true").json()["revision"], old)
        self.assertEqual(self.change("delete", name="a.txt", revision=old)[0], 409)
        self.assertEqual(self.change("index")[1]["embedded"], 1)

    def test_limits_and_access(self):
        for name in ("../x.md", ".hidden.txt", "nul.txt", "a.exe", "invalid.pdf"):
            self.assertEqual(self.upload({name: b"invalid"})[0], 422)
        self.assertEqual(self.client.post("/v1/documents", json={},
                                          headers={"origin": "https://example.org"}).status_code, 403)
        with TestClient(create_app({"a" * 32: self.rag})) as remote:
            self.assertEqual(remote.get("/v1/documents").status_code, 404)

    def test_csv_search_and_pdf_citation_pages(self):
        self.assertEqual(self.upload({"plan.csv": b"city,year\nBangalore,2040"})[0], 200)
        self.assertIn("Bangalore", self.rag.retrieve("2040", mode="bm25")[0]["text"])
        with patch("pypdf.PdfReader") as reader:
            reader.return_value.pages = [Mock(), Mock()]
            reader.return_value.pages[0].extract_text.return_value = "Preface"
            reader.return_value.pages[1].extract_text.return_value = "Mercury"
            self.assertEqual(self.upload({"plan.pdf": b"fake"})[0], 200)
        query = {"question": "Mercury", "mode": "bm25"}
        result = self.client.post("/v1/retrieve", json=query).json()[0]
        self.assertEqual((result["page"], result["text"]), (2, "Mercury"))
        self.rag.generator = Mock(return_value={"claims": [
            {"text": "Mercury", "evidence": [{"id": "S1", "quote": "Mercury"}]}]})
        claim = self.client.post("/v1/ask", json=query).json()["claims"][0]
        self.assertEqual(claim["citations"][0]["page"], 2)

    def test_productivity_and_exports(self):
        from io import BytesIO
        from docx import Document
        from openpyxl import load_workbook
        from pypdf import PdfReader
        files = {"policy.txt": b"Policy: Travel coverage\nPremium: 250 USD\nDue 2027-03-05.\nSubmit by 12 January 2027.\nExclusions: Flood",
                 "private.txt": b"Hidden: other workspace fixture"}
        self.assertEqual(self.upload(files)[0], 200)
        name = "policy.txt"
        doc = next(d for d in self.listing()["documents"] if d["name"] == name)
        self.assertEqual(doc["labels"]["category"], "Policy")
        self.assertTrue(doc["automatic"])
        for task in ("brief","detailed","report","timeline","records","classify"):
            response = self.analyze(task, name)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertNotIn("Hidden", response.text)
            items = response.json()["items"]
            self.assertTrue(items, task)
            for item in items:
                self.assertTrue(item["citations"])
                for ref in item["citations"]:
                    self.assertEqual(ref["file"],name)
                    self.assertIn(ref["quote"],files[name].decode())
        self.assertEqual([i["date"] for i in self.analyze("timeline",name).json()["items"]],
                         ["2027-01-12","2027-03-05"])
        self.assertEqual(self.analyze("brief",name,topic="absent").json()["items"],[])
        self.assertEqual(self.analyze("report","../other.txt",export_format="pdf").status_code,422)
        for fmt in ("pdf","docx","xlsx"):
            result = self.analyze("report",name,export_format=fmt)
            self.assertEqual(result.status_code,200)
            self.assertIn("no-store",result.headers["cache-control"])
            stream = BytesIO(result.content)
            if fmt=="pdf":
                text = " ".join(page.extract_text() for page in PdfReader(stream).pages)
            elif fmt=="docx":
                text = " ".join(p.text for p in Document(stream).paragraphs)
            else:
                text = str(list(load_workbook(stream).active.values))
            self.assertIn("policy.txt",text)
            self.assertIn("250 USD",text)
            self.assertNotIn("Hidden",text)
        (self.root / name).write_text("Changed")
        self.assertEqual(self.analyze("report",name,export_format="docx").status_code,409)

    def test_numeric_series_and_duplicates(self):
        from io import BytesIO
        from openpyxl import load_workbook
        a = "Project schedule includes a deadline for every team and each milestone has an owner."
        self.assertEqual(self.upload({"a.txt":a.encode(),"b.txt":(a+" Today.").encode(),
                         "chart.csv":b"Name,Sales\nA,10\nB,15\nC,unknown\nD,20",
                         "unsafe.txt":b"Field: =1+1"})[0],200)
        hits = self.analyze("classify","a.txt","b.txt").json()["items"]
        self.assertTrue(any(i.get("similarity",0)>.65 for i in hits))
        stats = self.analyze("insights","chart.csv").json()["series"][0]
        self.assertEqual((stats["mean"],stats["change"],stats["skipped"]),("15","10",1))
        self.assertEqual((stats["median"],stats["percent_change"],stats["largest_step"]),("15","100","5"))
        raw = self.analyze("records","unsafe.txt",export_format="xlsx")
        sheet = load_workbook(BytesIO(raw.content)).active
        self.assertEqual(sheet["B4"].value,"=1+1")
        self.assertEqual(sheet["B4"].data_type,"s")

    def analyze(self, task, *names, **options):
        return self.client.post("/v1/documents/analyze", json=dict(task=task, files=names, **options))

    @patch.dict(os.environ, DOCGEMS_DOCUMENT_KEYS="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    def test_office_and_table_analysis(self):
        from io import BytesIO
        from openpyxl import Workbook
        from pptx import Presentation
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE
        from pptx.util import Inches

        book = Workbook()
        book.active.title = "Budget"
        book.active.append(["Team", "Cost"])
        book.active.append(["Sales", 120])
        book.create_sheet("Hidden").sheet_state = "hidden"
        book["Hidden"].append(["Secret"])
        workbook = BytesIO()
        book.save(workbook)
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_textbox(0, 0, Inches(4), Inches(1)).text = "Annual report"
        chart = CategoryChartData()
        chart.categories = ["April", "May"]
        chart.add_series("Revenue", (100, 200))
        slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, Inches(1), Inches(4), Inches(3), chart)
        slide.shapes.add_table(1, 1, 0, 0, Inches(1), Inches(1)).table.cell(0, 0).text = "Forecast"
        slides = BytesIO()
        deck.save(slides)
        status, details = self.upload({"sales.xlsx": workbook.getvalue(), "report.pptx": slides.getvalue(),
                                       "log.csv": b'item,value\n"north,east",13'})
        self.assertEqual(status, 200, details)
        response = self.analyze("tables", "sales.xlsx", "report.pptx", "log.csv")
        self.assertEqual(response.status_code, 200, response.text)
        rows = response.json()["tables"]
        self.assertEqual(rows[0]["rows"][1], ["Sales", "120"])
        self.assertEqual(rows[1]["rows"][0], ["Category", "Revenue"])
        self.assertEqual(float(rows[1]["rows"][2][1]), 200)
        self.assertEqual(rows[2]["rows"], [["Forecast"]])
        self.assertEqual(rows[3]["rows"][1], ["north,east", "13"])
        self.assertNotIn("Secret", response.text)
        self.assertIn("Annual report", self.rag.retrieve("Annual", mode="bm25")[0]["text"])
        self.assertEqual(self.upload({"bad.xlsx": b"invalid"})[0], 422)

    @patch("rag_training.intelligence._groq_json")
    def test_cited_document_tasks_and_comparison(self, generate):
        self.assertEqual(self.upload({"a.txt": b"Sales reached 15.", "b.txt": b"Sales reached 20.",
                                      "other.txt": b"Private unrelated material."})[0], 200)
        self.assertTrue(self.listing()["documents"][0]["summary"])
        def item(text, key, quote):
            return dict(label="Sales", text=text, evidence=[dict(id=key, quote=quote)])
        first = item("Sales reached 15.", "S1", "Sales reached 15.")
        generate.return_value = {"items": [first, item("Sales reached 99.", "S1", "Sales reached 15."),
                                            item("Fake", "S2", "Fake")]}
        for task in ("summary", "facts", "faq", "quiz", "cards"):
            result = self.analyze(task, "a.txt")
            self.assertEqual(result.status_code, 200, result.text)
            answer, = result.json()["items"]
            self.assertEqual(answer["citations"][0]["file"], "a.txt")
            self.assertNotIn("other.txt", generate.call_args.args[1])
        self.assertEqual(self.analyze("compare", "a.txt").status_code, 422)
        self.assertEqual(self.analyze("compare", "a.txt", "b.txt").json()["items"], [])
        generate.return_value = {"items": [first, item("Sales reached 20.", "S2", "Sales reached 20.")]}
        self.assertEqual(len(self.analyze("compare", "a.txt", "b.txt").json()["items"]), 2)
        self.assertEqual(self.analyze("summary", "../a.txt").status_code, 422)
        self.assertEqual(self.analyze("summary", "a.txt", "a.txt").status_code, 422)
        (self.root / "a.txt").write_text("Changed outside DocGems")
        self.assertEqual(self.analyze("summary", "a.txt").status_code, 409)

    @patch("rag_training.intelligence._groq_json")
    def test_multilingual_sampling(self, generate):
        original = "बैठक सोमवार को है।"
        self.assertEqual(self.upload({"memo.txt": ((original + "\n") * 900).encode()})[0], 200)
        generate.return_value = {"items": [dict(label="Meeting", text="The meeting is on Monday.",
                                               evidence=[dict(id="S1", quote=original)])]}
        self.assertEqual(self.analyze("translate", "memo.txt").status_code, 422)
        data = self.analyze("translate", "memo.txt", language="English").json()
        self.assertTrue(data["partial"])
        self.assertEqual(data["items"][0]["citations"][0]["quote"], original)
        self.assertLessEqual(data["characters_used"], 12000)

    @patch.dict(os.environ, DOCGEMS_DOCUMENT_KEYS="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    @patch("rag_training.intelligence.ollama_json")
    def test_visual_analysis_uses_local_image(self, local):
        from io import BytesIO
        from PIL import Image
        image = BytesIO()
        Image.new("RGB", (1000, 1000), "red").save(image, format="PNG")
        with patch("rag_training.pipeline.image_text", return_value="Chart label"):
            self.assertEqual(self.upload({"chart.png": image.getvalue()})[0], 200)
        preview = self.client.get("/v1/documents/preview?name=chart.png").json()
        with patch.dict(os.environ, OLLAMA_VISION_MODEL=""):
            self.assertEqual(self.analyze("visual", "chart.png").status_code, 409)
        local.assert_not_called()
        with patch.dict(os.environ, OLLAMA_VISION_MODEL="fixture"):
            local.return_value = {"description": "Red square"}
            result = self.analyze("visual", "chart.png")
            self.assertEqual(result.json()["description"], "Red square")
            self.assertEqual(local.call_args.kwargs["image"], preview["image"])
        with patch.dict(os.environ, OLLAMA_VISION_MODEL="qwen3-vl:2b"):
            import base64
            self.assertEqual(self.analyze("visual", "chart.png").status_code, 200)
            for encoded, size in [(preview["image"], 1000), (local.call_args.kwargs["image"], 448)]:
                with Image.open(BytesIO(base64.b64decode(encoded))) as decoded:
                    self.assertEqual(decoded.size, (size, size))

    def test_docx(self):
        doc = Document()
        doc.add_paragraph("Heading")
        doc.add_table(rows=1, cols=1).cell(0, 0).text = "Data"
        file = self.root.parent / "report.docx"
        doc.save(file)
        self.assertEqual(read_document(file), "Heading\nData")
