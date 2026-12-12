"""Local PDF page rendering and OCR. PDFium calls must be serialized."""
import base64
import os
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from threading import Lock

from .runtime import check_time

_render_lock = Lock()
_ocr_lock = Lock()


def fingerprint(path):
    digest = sha256()
    with path.open("rb") as source:
        while data := source.read(1024 * 1024):
            digest.update(data)
    return digest.hexdigest()


def render(path, number):
    import pypdfium2 as pdfium
    with _render_lock, pdfium.PdfDocument(str(path)) as pdf:
        if not 0 <= number < len(pdf):
            raise ValueError("Invalid page")
        page = pdf[number]
        try:
            scale = min(2.5, 2000 / max(page.get_size()))
            bitmap = page.render(scale=scale)
            try:
                return bitmap.to_pil().convert("RGB"), len(pdf)
            finally:
                bitmap.close()
        finally:
            page.close()


@lru_cache(maxsize=1)
def engine():
    from rapidocr import RapidOCR
    return RapidOCR(params={"EngineConfig.onnxruntime.intra_op_num_threads": 2})


def recognize(path, number):
    if os.getenv("PDF_OCR", "true").lower() in ("false", "0", "off"):
        return ""
    with _ocr_lock:
        check_time()
        image, _ = render(path, number)
        result = engine()(image)
        return "\n".join(result.txts or ())


def pdf_preview(path, page):
    image, pages = render(path, page - 1)
    output = BytesIO()
    image.save(output, "PNG")
    return dict(image=base64.b64encode(output.getvalue()).decode(), pages=pages)
