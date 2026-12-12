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

    def test_docx(self):
        doc = Document()
        doc.add_paragraph("Heading")
        doc.add_table(rows=1, cols=1).cell(0, 0).text = "Data"
        file = self.root.parent / "report.docx"
        doc.save(file)
        self.assertEqual(read_document(file), "Heading\nData")
