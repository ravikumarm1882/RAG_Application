"""Local readers for worksheets, slide content and portable table data."""
import csv
from zipfile import ZipFile

from .document_crypto import binary, text_stream
from .runtime import check_time

IMAGES = {".png", ".jpg", ".jpeg", ".webp"}


def check_office(path):
    with binary(path) as stream, ZipFile(stream) as archive:
        if sum(entry.file_size for entry in archive.infolist()) > 64 * 1024**2:
            raise ValueError("Document too large.")


def cells(row):
    return ["" if cell is None else str(cell).strip() for cell in row]


def sheets(path):
    from openpyxl import load_workbook
    check_office(path)
    with binary(path) as stream:
        book = load_workbook(stream, read_only=True, data_only=True, keep_links=False)
        try:
            available = 500000
            for sheet in book.worksheets:
                if sheet.sheet_state != "visible":
                    continue
                if (sheet.max_column or 0) * (sheet.max_row or 0) > available:
                    raise ValueError("Worksheet too large.")
                rows = []
                for row in sheet.iter_rows(values_only=True):
                    check_time()
                    available -= len(row)
                    if available < 0:
                        raise ValueError("Workbook too large.")
                    values = cells(row)
                    if any(values):
                        rows.append(values)
                if rows:
                    yield sheet.title, rows
        finally:
            book.close()


def slide_parts(path):
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    check_office(path)

    def contents(shapes):
        for shape in shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                yield from contents(shape.shapes)
            elif shape.has_table:
                yield "Table", [cells(c.text for c in row.cells) for row in shape.table.rows]
            elif shape.has_chart:
                chart = shape.chart
                title = chart.chart_title.text_frame.text if chart.has_title else "Chart"
                for plot in chart.plots:
                    series = list(plot.series)
                    if not series:
                        continue
                    labels = [c.label for c in plot.categories]
                    data = [s.values for s in series]
                    rows = [["Category", *(s.name or "Series" for s in series)]]
                    for i in range(max(map(len, data))):
                        label = labels[i] if i < len(labels) else str(i + 1)
                        rows.append(cells([label, *(v[i] if i < len(v) else None for v in data)]))
                    yield title or "Chart", rows
            elif shape.has_text_frame and shape.text.strip():
                yield "", shape.text.strip()

    with binary(path) as stream:
        slides = Presentation(stream).slides
    for number, slide in enumerate(slides, 1):
        check_time()
        for label, content in contents(slide.shapes):
            yield f"Slide {number} {label}".strip(), content


def office_text(path, suffix):
    blocks = sheets(path) if suffix == ".xlsx" else slide_parts(path)
    lines = []
    for label, part in blocks:
        if isinstance(part, str):
            lines.append(f"{label}: {part}")
        else:
            lines.append(label)
            lines.extend(" | ".join(row) for row in part)
    return "\n".join(lines)


def tables(path):
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        yield from sheets(path)
    elif suffix == ".pptx":
        for label, part in slide_parts(path):
            if isinstance(part, list):
                yield label, part
    elif suffix == ".csv":
        with text_stream(path, newline="") as source:
            yield "CSV", csv.reader(source)
    elif suffix == ".docx":
        from docx import Document
        check_office(path)
        with binary(path) as source:
            document = Document(source)
        for i, table in enumerate(document.tables, 1):
            yield f"Table {i}", ([c.text for c in row.cells] for row in table.rows)
    elif suffix == ".pdf":
        import pdfplumber
        with binary(path) as stream, pdfplumber.open(stream) as pdf:
            for i, page in enumerate(pdf.pages, 1):
                check_time()
                for table in page.extract_tables():
                    yield f"Page {i}", table
                page.close()
