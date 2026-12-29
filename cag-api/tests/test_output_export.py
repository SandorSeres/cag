import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest


sys.path.insert(0, str(Path(__file__).parents[1]))

from output_export import render_markdown


ANSWER = (
    "# Árvíztűrő tükörfúrógép\n\n"
    "A **magyar** dokumentum őrzi az ékezeteket.\n\n"
    "| Név | Érték |\n| --- | --- |\n| Ár | 12 |\n\n"
    "- Első pont\n- Második pont\n\n"
    "Források:\n- [D001] [Jókai Mór: Az arany ember](https://example.com/arany-ember.pdf)"
)


def test_export_preserves_unicode_table_and_sources():
    docx = render_markdown(ANSWER, "docx")
    pdf = render_markdown(ANSWER, "pdf")

    assert docx.startswith(b"PK")
    assert pdf.startswith(b"%PDF")
    from docx import Document
    parsed = Document(BytesIO(docx))
    text = "\n".join(paragraph.text for paragraph in parsed.paragraphs)
    assert "Árvíztűrő" in text
    assert "Jókai Mór: Az arany ember" in text
    assert parsed.tables[0].cell(1, 0).text == "Ár"


@pytest.mark.parametrize("fmt", ["pdf", "docx"])
def test_export_rejects_empty_answer(fmt):
    with pytest.raises(ValueError):
        render_markdown("  \n", fmt)


def test_export_rejects_unknown_format():
    with pytest.raises(ValueError):
        render_markdown("# Hello", "html")


def test_source_list_without_blank_line_is_exported_as_list():
    from docx import Document

    document = Document(BytesIO(render_markdown(ANSWER, "docx")))
    source_items = [paragraph for paragraph in document.paragraphs
                    if paragraph.text.startswith("[D001]")]

    assert len(source_items) == 1
    assert source_items[0].style.name == "List Bullet"


def test_export_contains_clickable_source_links():
    docx = render_markdown(ANSWER, "docx")
    pdf = render_markdown(ANSWER, "pdf")

    with ZipFile(BytesIO(docx)) as archive:
        relationships = archive.read("word/_rels/document.xml.rels").decode()
        document_xml = archive.read("word/document.xml").decode()
    assert "https://example.com/arany-ember.pdf" in relationships
    assert "w:hyperlink" in document_xml
    assert b"/URI" in pdf
    assert b"https://example.com/arany-ember.pdf" in pdf
