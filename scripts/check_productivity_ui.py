"""Exercise the real document routes and downloads without a network or model."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect

from rag_training.api import create_app
from rag_training.pipeline import RAGPipeline


def main():
    original = os.environ.copy()
    with TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
        docs = Path(tmp)/"docs"
        docs.mkdir()
        os.environ["RAG_DOCS_DIR"] = str(docs)
        (docs/"policy.txt").write_text("Policy: Travel coverage\nDeadline: 2027-04-20\nSubmit by May 6, 2027.")
        (docs/"sales.csv").write_text("Month,Revenue\nJan,12\nFeb,15\nMar,18")
        rag = RAGPipeline(Path(tmp)/"index", embedder=lambda _: [1.,0.], embedding_model="fixture")
        rag.index(docs)
        with patch("rag_training.api.load_dotenv"), patch("rag_training.api.RAGPipeline", return_value=rag):
            app = create_app(per_minute=300)
        client = TestClient(app,client=("127.0.0.1",3333),base_url="http://localhost")
        def handle(route):
            req = route.request
            u = urlsplit(req.url)
            if u.netloc != "localhost":
                return route.abort()
            headers = {"Content-Type":"application/json"} if req.method=="POST" else {}
            result = client.request(req.method,req.url,content=req.post_data_buffer,headers=headers)
            return route.fulfill(status=result.status_code,body=result.content,
                                 headers={k:v for k,v in result.headers.items() if k not in ("content-length","content-encoding")})
        # Keep browser environment variables and PATH when launching the browser.
        with patch.dict(os.environ, original, clear=True):
            browser_checks(client, handle)


def browser_checks(client,handle):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({} if Path(pw.chromium.executable_path).exists() else {"channel":"chrome"}))
        for width in (1280,390):
            page = browser.new_page(viewport={"width":width,"height":850})
            errors = []
            page.on("pageerror",lambda error: errors.append(str(error)))
            page.route("**/*",handle)
            page.goto("http://localhost/documents")
            page.get_by_role("button",name="Analyze",exact=True).first.click(timeout=6000)
            page.locator("#studioTask").select_option("report")
            page.locator("#studioRun").click()
            expect(page.locator("#studioOutput")).to_contain_text("Travel coverage")
            for ext in ("pdf","docx","xlsx"):
                with page.expect_download(timeout=8000) as result:
                    page.locator(f'[data-format="{ext}"]').click()
                assert result.value.path().read_bytes().startswith(b"%PDF" if ext=="pdf" else b"PK")
            page.get_by_role("button",name="Analyze",exact=True).last.click()
            page.locator("#studioTask").select_option("insights")
            page.locator("#studioRun").click()
            expect(page.locator("#studioOutput svg")).to_be_visible()
            expect(page.locator("#studioOutput")).to_contain_text("Mean 15")
            assert not errors, errors
            assert page.locator("#studio").evaluate("e=>e.scrollWidth<=e.clientWidth+2")
            page.close()
            print("Document tools passed",width)
        browser.close()
    client.close()


if __name__ == "__main__":
    main()
