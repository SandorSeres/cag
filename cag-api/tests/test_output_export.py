import sys
from io import BytesIO
from pathlib import Path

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
