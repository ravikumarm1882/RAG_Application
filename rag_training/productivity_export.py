"""Create attachment bytes from server-generated, workspace-scoped evidence."""
from io import BytesIO
import re
from xml.sax.saxutils import escape

from fastapi import HTTPException, Response

TITLES = {"brief":"Executive summary","detailed":"Detailed summary","timeline":"Timeline",
          "classify":"Classification and overlap","records":"Extracted fields","report":"Evidence report",
          "insights":"Table and chart analysis","tables":"Extracted tables"}
TYPES = {"pdf":"application/pdf",
         "docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         "xlsx":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def clean(value):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", " ", str(value))


def rows(data):
    for item in data.get("items", []):
        for ref in item["citations"]:
            where = "Page "+str(ref["page"]) if ref.get("page") else "Line "+str(ref["start"])
            yield item["label"],item["text"],ref["file"],where,ref["quote"]
    for group in data.get("series", []):
        stats = ", ".join(f"{k} {group[k]}" for k in ("count","skipped","minimum","maximum","mean","median","total","change"))
        stats += f", largest step {group['largest_step']} (rows {group['from_row']} to {group['to_row']})"
        if group["percent_change"] is not None:
            stats += f", change {float(group['percent_change']):.2f}%"
        yield group["column"],stats,group["file"],group["label"],group["unit"]
        for i,label,value in group["points"]:
            yield label,value,group["file"],group["label"]+" · row "+str(i),group["column"]+" "+group["unit"]
    for t in data.get("tables", []):
        for i,row in enumerate(t["rows"],1):
            yield "Row "+str(i)," | ".join(row),t["file"],t["label"],""


def workbook(stream,title,note,records):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    book = Workbook()
    sheet = book.active
    sheet.title = "Evidence"
    for letter,width in zip("ABCDE",(32,58,28,24,64)):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "A4"
    for i,row in enumerate([(title,), (note,), ("Finding","Value","Source","Location","Evidence or unit"),*records],1):
        for j,text in enumerate(row,1):
            cell = sheet.cell(i,j)
            cell.value = text
            cell.data_type = "s"  # Treat untrusted formulas as literal text.
            cell.alignment = Alignment(wrap_text=True,vertical="top")
            if i in (1,3):
                cell.fill = PatternFill("solid",fgColor="11665F")
                cell.font = Font(bold=True,color="FFFFFF")
    sheet.auto_filter.ref = f"A3:E{sheet.max_row}"
    book.save(stream)


def word(stream,title,note,records):
    from docx import Document
    document = Document()
    document.add_heading(title,0)
    document.add_paragraph(note)
    for i,(label,value,name,where,quote) in enumerate(records,1):
        document.add_heading(f"{i}. {label}",2)
        document.add_paragraph(value)
        document.add_paragraph(f"{name} · {where}",style="Caption")
        if quote:
            document.add_paragraph(quote,style="Quote")
    document.save(stream)


def pdf(stream,title,note,records):
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.pagesizes import A4
    styles = getSampleStyleSheet()
    styles["Heading2"].textColor = "#11665F"
    story = []
    def add(text,style):
        try:
            text.encode("cp1252")
        except UnicodeEncodeError:
            raise HTTPException(422, "For this writing system choose Print / Save PDF or Word to preserve characters.") from None
        story.append(Paragraph(escape(text),styles[style]))
    add(title,"Title")
    add(note,"Normal")
    for i,(label,value,name,where,quote) in enumerate(records,1):
        add(f"{i}. {label}","Heading2")
        add(value,"BodyText")
        add(f"{name} · {where}","Italic")
        if quote:
            add(quote,"BodyText")
        story.append(Spacer(1,8))
    def footer(canvas,doc):
        canvas.drawString(48,28,f"DocGems   /   {doc.page}")
    SimpleDocTemplate(stream,pagesize=A4,title=title,leftMargin=48,rightMargin=48,
                      topMargin=48,bottomMargin=48).build(story,onFirstPage=footer,onLaterPages=footer)


def attachment(data,query):
    fmt = query.export_format
    title = "DocGems — "+TITLES[query.task]
    note = ("Partial results. " if data.get("partial") else "")+"Verify against the original documents."
    if query.topic.strip():
        note += " Focus: "+clean(query.topic.strip())
    records = []
    size = 0
    for row in rows(data):
        size += sum(map(len,row))
        if len(records)>=2000 or size>600000 or max(map(len,row))>16000:
            raise HTTPException(413,"Export too large. Select fewer files or use JSON.")
        records.append(tuple(map(clean,row)))
    if not records:
        raise HTTPException(422,"No findings to export.")
    stream = BytesIO()
    {"xlsx":workbook,"docx":word,"pdf":pdf}[fmt](stream,title,note,records)
    return Response(stream.getvalue(),media_type=TYPES[fmt],headers={"Cache-Control":"private, no-store",
        "Content-Disposition":f'attachment; filename="DocGems-{query.task}.{fmt}"'})
