"""Convert CAG answer Markdown to downloadable DOCX and PDF documents."""
from __future__ import annotations

import re
from io import BytesIO
from html import escape
from pathlib import Path

import markdown
from bs4 import BeautifulSoup, NavigableString, Tag


def _inline_text(element: Tag) -> str:
    return element.get_text(" ", strip=True)


def render_markdown(text: str, fmt: str) -> bytes:
    if fmt not in ("pdf", "docx"):
        raise ValueError("Unsupported export format")
    if not text.strip():
        raise ValueError("The answer is empty")
    text = re.sub(r"(?im)^(Források:)[ \t]*\n(?=[ \t]*[-+*])", r"\1\n\n", text)
    html = markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists"])
    soup = BeautifulSoup(html, "html.parser")
    if fmt == "docx":
        return _docx(soup)
    return _pdf(soup)


def _docx(soup: BeautifulSoup) -> bytes:
    from docx import Document
    from docx.shared import Pt

    document = Document()
    document.styles["Normal"].font.size = Pt(10)
    for node in soup.contents:
        if not isinstance(node, Tag):
            continue
        name = node.name.lower()
        if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            document.add_heading(_inline_text(node), level=min(4, int(name[1])))
        elif name == "p":
            paragraph = document.add_paragraph()
            _add_runs(paragraph, node)
        elif name in ("ul", "ol"):
            for item in node.find_all("li", recursive=False):
                paragraph = document.add_paragraph(style="List Bullet" if name == "ul" else "List Number")
                _add_runs(paragraph, item)
        elif name == "table":
            rows = node.find_all("tr")
            if not rows:
                continue
            width = max(len(row.find_all(["th", "td"], recursive=False)) for row in rows)
            table = document.add_table(rows=len(rows), cols=width)
            table.style = "Table Grid"
            for row_index, row in enumerate(rows):
                for column_index, cell in enumerate(row.find_all(["th", "td"], recursive=False)):
                    table.cell(row_index, column_index).text = _inline_text(cell)
        elif name == "pre":
            document.add_paragraph(node.get_text(), style="Normal")
        elif name == "blockquote":
            document.add_paragraph(_inline_text(node), style="Quote")
        elif name == "hr":
            document.add_paragraph(" ")
        else:
            document.add_paragraph(_inline_text(node))
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _add_runs(paragraph, element: Tag) -> None:
    for child in element.children:
        if isinstance(child, NavigableString):
            paragraph.add_run(str(child))
        elif isinstance(child, Tag):
            if child.name == "a" and child.get("href"):
                _add_hyperlink(paragraph, child)
                continue
            run = paragraph.add_run(child.get_text())
            run.bold = child.name in ("strong", "b")
            run.italic = child.name in ("em", "i")


def _add_hyperlink(paragraph, element: Tag) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.opc.constants import RELATIONSHIP_TYPE as RT

    hyperlink = OxmlElement("w:hyperlink")
    relationship = paragraph.part.relate_to(element["href"], RT.HYPERLINK, is_external=True)
    hyperlink.set(qn("r:id"), relationship)
    run = paragraph.add_run(element.get_text())
    run.underline = True
    hyperlink.append(run._r)
    paragraph._p.append(hyperlink)


def _pdf(soup: BeautifulSoup) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Preformatted
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    font_path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    bold_path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
    if not font_path.is_file() or not bold_path.is_file():
        raise RuntimeError("PDF Unicode fonts are not installed")
    if "CAGUnicode" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("CAGUnicode", str(font_path)))
        pdfmetrics.registerFont(TTFont("CAGUnicodeBold", str(bold_path)))
        pdfmetrics.registerFontFamily("CAGUnicode", normal="CAGUnicode", bold="CAGUnicodeBold")
    styles = getSampleStyleSheet()
    base = ParagraphStyle("ExportBody", parent=styles["Normal"], fontName="CAGUnicode",
                          fontSize=9, leading=14, spaceAfter=7, alignment=TA_LEFT, wordWrap="CJK")
    headings = {
        level: ParagraphStyle("ExportH" + str(level), parent=base, fontName="CAGUnicodeBold",
                              fontSize=max(11, 19 - 2 * level), leading=max(16, 23 - 2 * level),
                              spaceBefore=9, spaceAfter=8)
        for level in range(1, 7)
    }
    story = []
    for node in soup.contents:
        if not isinstance(node, Tag):
            continue
        name = node.name.lower()
        if name.startswith("h") and len(name) == 2 and name[1].isdigit():
            story.append(Paragraph(escape(_inline_text(node)), headings[int(name[1])]))
        elif name == "p":
            story.append(Paragraph(_pdf_inline(node), base))
        elif name in ("ul", "ol"):
            for number, item in enumerate(node.find_all("li", recursive=False), 1):
                marker = "•" if name == "ul" else str(number) + "."
                story.append(Paragraph(escape(marker) + "  " + _pdf_inline(item), base))
        elif name == "table":
            rows = []
            for row in node.find_all("tr"):
                rows.append([Paragraph(escape(_inline_text(cell)), base)
                             for cell in row.find_all(["th", "td"], recursive=False)])
            if rows:
                width = max(len(row) for row in rows)
                rows = [row + [""] * (width - len(row)) for row in rows]
                table = Table(rows, colWidths=[174 * mm / width] * width, repeatRows=1, hAlign="LEFT")
                table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), .4, colors.grey),
                                           ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                           ("LEFTPADDING", (0, 0), (-1, -1), 5),
                                           ("RIGHTPADDING", (0, 0), (-1, -1), 5)]))
                story.append(table)
                story.append(Spacer(1, 6))
        elif name == "pre":
            story.append(Preformatted(node.get_text(), base, maxLineLength=95))
        elif name == "blockquote":
            story.append(Paragraph(_pdf_inline(node), base))
        elif name == "hr":
            story.append(Spacer(1, 10))
        else:
            story.append(Paragraph(escape(_inline_text(node)), base))
    output = BytesIO()
    SimpleDocTemplate(output, pagesize=A4, rightMargin=18 * mm, leftMargin=18 * mm,
                      topMargin=18 * mm, bottomMargin=18 * mm).build(story)
    return output.getvalue()


def _pdf_inline(element: Tag) -> str:
    parts = []
    for child in element.children:
        if isinstance(child, NavigableString):
            parts.append(escape(str(child)))
        elif isinstance(child, Tag):
            inner = _pdf_inline(child)
            if child.name in ("strong", "b"):
                parts.append("<b>" + inner + "</b>")
            elif child.name in ("em", "i"):
                parts.append("<i>" + inner + "</i>")
            elif child.name == "a" and child.get("href"):
                parts.append('<link href="' + escape(child["href"], quote=True) + '">' + inner + "</link>")
            else:
                parts.append(inner)
    return "".join(parts)
