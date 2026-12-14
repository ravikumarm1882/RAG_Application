"""Local PDF page rendering and OCR. PDFium calls must be serialized."""
import base64
import os
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from threading import Lock

from .document_crypto import binary
from .runtime import check_time

_render_lock = Lock()
_ocr_lock = Lock()


def fingerprint(path):
    digest = sha256()
    with binary(path) as source:
        while data := source.read(1024 * 1024):
            digest.update(data)
    return digest.hexdigest()


def render(path, number):
    import pypdfium2 as pdfium
    with _render_lock, binary(path) as stream, pdfium.PdfDocument(stream) as pdf:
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


def encoded_preview(image, pages, max_edge):
    if max_edge:
        image.thumbnail((max_edge, max_edge))
    output = BytesIO()
    image.save(output, "PNG")
    return dict(image=base64.b64encode(output.getvalue()).decode(), pages=pages)


def pdf_preview(path, page, *, max_edge=None):
    image, pages = render(path, page - 1)
    return encoded_preview(image, pages, max_edge)


def picture(path):
    from PIL import Image, ImageOps
    with binary(path) as stream, Image.open(stream) as source:
        if source.format not in {"PNG", "JPEG", "WEBP"} or source.width * source.height > 25000000:
            raise ValueError("Use a PNG, JPEG or WebP image up to 25 megapixels.")
        image = ImageOps.exif_transpose(source).convert("RGB")
        image.thumbnail((2000, 2000))
        return image


def image_text(path):
    image = picture(path)
    with _ocr_lock:
        check_time()
        return "\n".join(engine()(image).txts or ()).strip()


def image_preview(path, *, max_edge=None):
    return encoded_preview(picture(path), 1, max_edge)
