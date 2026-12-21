from io import BytesIO

from docx import Document
from PIL import Image
from pptx import Presentation
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app.domain.source_chunk import ParserErrorCode
from app.services.parsers.common import chunk_text
from app.services.parsers.docx import parse_docx
from app.services.parsers.pdf import parse_pdf
from app.services.parsers.pptx import parse_pptx


def _image_bytes() -> bytes:
    image = Image.new("RGB", (8, 8), color="white")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _pdf_fixture() -> bytes:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(72, 720, "Linear algebra basis")
    pdf.showPage()
    pdf.drawImage(ImageReader(BytesIO(_image_bytes())), 72, 650, width=40, height=40)
    pdf.showPage()
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def test_pdf_reports_page_locations_and_image_or_empty_gaps() -> None:
    units = parse_pdf(_pdf_fixture())

    assert units[0].text == "Linear algebra basis"
    assert units[0].location == {
        "page": 1,
        "char_start": 0,
        "char_end": len(units[0].text),
    }
    assert units[0].status == "parsed"
    assert units[1].status == "needs_confirmation"
    # An 8x8 decorative icon is ignored instead of becoming an unreadable-image gap.
    assert ParserErrorCode.EMPTY_PAGE.value in units[1].error_codes
    assert ParserErrorCode.UNREADABLE_IMAGE.value not in units[1].error_codes
    assert units[2].status == "needs_confirmation"
    assert ParserErrorCode.EMPTY_PAGE.value in units[2].error_codes


def test_pdf_malformed_input_is_an_explicit_failed_unit() -> None:
    unit = parse_pdf(b"not a pdf")[0]

    assert unit.status == "failed"
    assert ParserErrorCode.INVALID_FILE.value in unit.error_codes


def test_pptx_preserves_slide_title_and_ignores_decoration_icon() -> None:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "Vectors"
    slide.placeholders[1].text = "A vector has magnitude and direction."
    slide.shapes.add_picture(BytesIO(_image_bytes()), 0, 0, width=100_000, height=100_000)
    buffer = BytesIO()
    presentation.save(buffer)

    units = parse_pptx(buffer.getvalue())

    assert units[0].text.startswith("Vectors\nA vector has magnitude")
    assert units[0].location == {"slide": 1, "title": "Vectors"}
    assert units[0].status == "parsed"
    assert units[0].error_codes == ()


def test_pptx_malformed_input_is_an_explicit_failed_unit() -> None:
    unit = parse_pptx(b"not a presentation")[0]

    assert unit.status == "failed"
    assert ParserErrorCode.INVALID_FILE.value in unit.error_codes


def test_docx_preserves_heading_path_and_paragraph_numbers_without_pages() -> None:
    document = Document()
    document.add_heading("Chapter One", level=1)
    document.add_paragraph("Definitions and notation.")
    document.add_heading("Basis", level=2)
    document.add_paragraph("A basis spans the vector space.")
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "Table evidence"
    buffer = BytesIO()
    document.save(buffer)

    units = parse_docx(buffer.getvalue())

    paragraph = next(unit for unit in units if unit.text == "A basis spans the vector space.")
    assert paragraph.location == {
        "paragraph": 4,
        "heading_path": ["Chapter One", "Basis"],
    }
    table_unit = next(unit for unit in units if unit.text == "Table evidence")
    assert table_unit.location == {
        "table": 1,
        "row": 1,
        "cell": 1,
        "heading_path": ["Chapter One", "Basis"],
    }
    assert "page" not in paragraph.location


def test_chunk_text_preserves_offsets_and_overlapping_context() -> None:
    chunks = chunk_text("abcdef" * 3, max_chars=10, overlap=2)

    assert [(chunk.text, chunk.char_start, chunk.char_end) for chunk in chunks] == [
        ("abcdefabcd", 0, 10),
        ("cdefabcdef", 8, 18),
    ]
