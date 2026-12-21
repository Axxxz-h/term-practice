from io import BytesIO

from docx import Document
from docx.shared import Inches as DocxInches
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.chart.data import ChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app.domain.source_chunk import ParserErrorCode
from app.services.parsers.docx import parse_docx
from app.services.parsers.image import parse_image
from app.services.parsers.pdf import parse_pdf
from app.services.parsers.pptx import parse_pptx


def _text_image_bytes(
    text: str,
    *,
    size: tuple[int, int] = (1200, 280),
    background: str = "white",
    foreground: str = "black",
) -> bytes:
    image = Image.new("RGB", size, background)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=48)
    draw.text((50, 90), text, fill=foreground, font=font)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_standalone_image_is_ocr_parsed_with_metadata() -> None:
    units = parse_image(_text_image_bytes("Gradient descent update rule"))

    assert len(units) == 1
    unit = units[0]
    assert unit.status == "parsed"
    assert "Gradient descent update rule" in unit.text
    assert unit.location["page"] == 1
    assert unit.location["image"] is True
    assert unit.location["char_start"] == 0
    assert unit.location["char_end"] == len(unit.text)
    ocr = unit.location["ocr"]
    assert ocr["engine"] == "rapidocr"
    assert ocr["images"] == 1
    assert ocr["recognized_images"] == 1
    assert ocr["failed_images"] == 0
    assert ocr["avg_score"] >= 0.8


def test_standalone_image_on_dark_background_is_readable() -> None:
    unit = parse_image(
        _text_image_bytes("Dark mode slide title", background="#101820", foreground="white")
    )[0]

    assert unit.status == "parsed"
    assert "Dark mode slide title" in unit.text


def test_standalone_invalid_and_textless_images_need_confirmation() -> None:
    invalid = parse_image(b"not an image")[0]
    assert invalid.status == "failed"
    assert ParserErrorCode.INVALID_FILE.value in invalid.error_codes

    blank = Image.new("RGB", (1000, 600), color="white")
    buffer = BytesIO()
    blank.save(buffer, format="PNG")
    textless = parse_image(buffer.getvalue())[0]
    assert textless.status == "needs_confirmation"
    assert ParserErrorCode.UNREADABLE_IMAGE.value in textless.error_codes

    tiny = Image.new("RGB", (8, 8), color="white")
    tiny_buffer = BytesIO()
    tiny.save(tiny_buffer, format="PNG")
    icon = parse_image(tiny_buffer.getvalue())[0]
    assert icon.status == "needs_confirmation"
    assert ParserErrorCode.UNREADABLE_IMAGE.value in icon.error_codes


def test_scanned_pdf_page_uses_full_page_ocr() -> None:
    image = _text_image_bytes("Algorithm complexity O(n log n)")
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(600, 300))
    pdf.drawImage(ImageReader(BytesIO(image)), 0, 0, width=600, height=140)
    pdf.showPage()
    pdf.save()

    units = parse_pdf(buffer.getvalue())

    assert len(units) == 1
    unit = units[0]
    assert unit.status == "parsed"
    assert "Algorithm complexity O(n log n)" in unit.text
    assert unit.location["page"] == 1
    ocr = unit.location["ocr"]
    assert ocr["full_page"] is True
    assert ocr["recognized_images"] == 1
    assert "char_start" in unit.location and "char_end" in unit.location


def test_pdf_keeps_native_text_and_adds_embedded_image_ocr() -> None:
    image = _text_image_bytes("Diagram label: Binary search tree")
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(600, 500))
    pdf.drawString(
        72,
        450,
        "Native slide notes about trees: a binary search tree keeps the left subtree smaller "
        "and the right subtree larger for every node.",
    )
    pdf.drawImage(ImageReader(BytesIO(image)), 60, 180, width=480, height=120)
    pdf.showPage()
    pdf.save()

    unit = parse_pdf(buffer.getvalue())[0]

    assert unit.status == "parsed"
    assert "Native slide notes about trees" in unit.text
    assert "Binary search tree" in unit.text
    assert unit.location["ocr"]["recognized_images"] == 1
    assert unit.location["ocr"]["full_page"] is False


def test_pptx_picture_and_chart_are_extracted_as_text() -> None:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    slide.shapes.title.text = "Complexity"
    slide.shapes.add_picture(
        BytesIO(_text_image_bytes("Insertion sort builds sorted prefix")),
        Inches(0.5),
        Inches(1.5),
        width=Inches(8),
        height=Inches(1.8),
    )
    data = ChartData()
    data.categories = ["Base", "Worst"]
    data.add_series("Time", (0.5, 2.5))
    chart_shape = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED,
        Inches(0.5),
        Inches(3.5),
        Inches(6),
        Inches(3),
        data,
    )
    chart_shape.chart.has_title = True
    chart_shape.chart.chart_title.text_frame.text = "Runtime"
    buffer = BytesIO()
    presentation.save(buffer)

    unit = parse_pptx(buffer.getvalue())[0]

    assert unit.status == "parsed"
    assert ParserErrorCode.UNREADABLE_IMAGE.value not in unit.error_codes
    assert ParserErrorCode.UNREADABLE_CHART.value not in unit.error_codes
    assert "Complexity" in unit.text
    assert "Insertion sort builds sorted prefix" in unit.text
    assert "Runtime" in unit.text
    assert "Base | Worst" in unit.text
    assert "Time：0.5, 2.5" in unit.text
    assert unit.location["ocr"]["recognized_images"] == 1


def test_docx_inline_picture_is_ocr_merged_into_paragraph() -> None:
    document = Document()
    document.add_heading("Sorting Notes", level=1)
    paragraph = document.add_paragraph("Key idea: ")
    paragraph.add_run().add_picture(
        BytesIO(_text_image_bytes("Quicksort average case is O(n log n)")),
        width=DocxInches(5),
    )
    document.add_paragraph("Always mention the pivot.")
    buffer = BytesIO()
    document.save(buffer)

    units = parse_docx(buffer.getvalue())

    combined = "\n".join(unit.text for unit in units)
    assert "Quicksort average case is O(n log n)" in combined
    assert "Always mention the pivot." in combined
    image_unit = next(unit for unit in units if "Quicksort" in unit.text)
    assert image_unit.status == "parsed"
    assert "Key idea:" in image_unit.text
    assert image_unit.location["ocr"]["recognized_images"] == 1
    assert "paragraph" in image_unit.location