"""Exercise DocGems and local Ollama on a synthetic chart, without using account files."""
import base64
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from dotenv import dotenv_values
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from rag_training.api import create_app
from rag_training.media import pdf_preview, render
from rag_training.pipeline import RAGPipeline


def chart(path):
    pdf = PdfWriter()
    pdf.add_blank_page(width=400, height=280)
    page = pdf.add_blank_page(width=400, height=280)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    stream = DecodedStreamObject()
    stream.set_data(b"""0.15 0.35 0.75 rg 80 45 80 70 re f 240 45 80 140 re f
0 g 2 w 35 45 m 365 45 l S
BT /F1 21 Tf 105 235 Td (Orders by month) Tj ET
BT /F1 18 Tf 103 125 Td (100) Tj ET
BT /F1 18 Tf 263 195 Td (200) Tj ET
BT /F1 18 Tf 92 18 Td (March) Tj ET
BT /F1 18 Tf 260 18 Td (April) Tj ET""")
    page[NameObject("/Contents")] = pdf._add_object(stream)
    pdf.write(path)


def main():
    config = dotenv_values(Path(__file__).resolve().parents[1] / ".env")
    model = os.getenv("OLLAMA_VISION_MODEL") or config.get("OLLAMA_VISION_MODEL")
    if not model:
        raise SystemExit("Set OLLAMA_VISION_MODEL first.")
    url = os.getenv("OLLAMA_BASE_URL") or config.get("OLLAMA_BASE_URL") or "http://127.0.0.1:11434"
    with TemporaryDirectory() as temp:
        root = Path(temp) / "docs"
        root.mkdir()
        pdf = root / "chart.pdf"
        chart(pdf)
        if render(pdf, 1)[0].getextrema()[0][0] == 255:
            raise SystemExit("Test chart rendered blank.")
        (root / "chart.png").write_bytes(base64.b64decode(pdf_preview(pdf, 2)["image"]))
        settings = dict(PRIVACY_MODE="private", APP_ENV="development", RAG_DOCS_DIR=str(root),
                        OLLAMA_BASE_URL=url, OLLAMA_VISION_MODEL=model)
        with patch.dict(os.environ, settings, clear=True), patch("rag_training.api.load_dotenv"):
            pipeline = RAGPipeline(Path(temp) / "index", embedder=lambda _: [1., 0.], embedding_model="fixture")
            with patch("rag_training.api.RAGPipeline", return_value=pipeline):
                app = create_app()
            with TestClient(app, client=("127.0.0.1", 5000), base_url="http://localhost") as client:
                for name, page in [("chart.png", 1), ("chart.pdf", 2)]:
                    start = monotonic()
                    result = client.post("/v1/documents/analyze", json={
                        "task": "visual", "files": [name], "page": page, "language": "English"})
                    if not result.is_success:
                        raise SystemExit(f"{name}: {result.status_code} {result.json()['detail']}")
                    data = result.json()
                    print(f"{model} {name} page {page} ({monotonic()-start:.1f}s): {data['description']}", flush=True)
                    if data["file"] != name or data["page"] != page or not data.get("source_hash"):
                        raise SystemExit("Unexpected visual source.")
                    if not all(term in data["description"].casefold() for term in ("march", "april", "100", "200")):
                        raise SystemExit("Check interpretation: expected March 100 and April 200.")


if __name__ == "__main__":
    main()
