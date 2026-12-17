from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from app.domain.source_chunk import ParserErrorCode
from app.services.parsers.common import ParsedSourceUnit, buffer_bytes, failed_document_unit


def parse_pptx(content: bytes) -> list[ParsedSourceUnit]:
    try:
        presentation = Presentation(buffer_bytes(content))
    except Exception:  # noqa: BLE001 - malformed office packages raise library-specific errors.
        return failed_document_unit()

    units: list[ParsedSourceUnit] = []
    for slide_number, slide in enumerate(presentation.slides, start=1):
        title_shape = slide.shapes.title
        title = title_shape.text.strip() if title_shape is not None else ""
        texts: list[str] = []
        issues: set[str] = set()
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False):
                text = shape.text.strip()
                if text:
                    texts.append(text)
            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    values = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                    if values:
                        texts.append(" | ".join(values))
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                issues.add(ParserErrorCode.UNREADABLE_IMAGE.value)
            if getattr(shape, "has_chart", False):
                issues.add(ParserErrorCode.UNREADABLE_CHART.value)

        text = "\n".join(texts)
        if not text.strip() and not issues:
            issues.add(ParserErrorCode.EMPTY_SOURCE.value)
        units.append(
            ParsedSourceUnit(
                unit_key=f"slide:{slide_number}",
                text=text,
                location={"slide": slide_number, "title": title},
                status="parsed" if text.strip() and not issues else "needs_confirmation",
                error_codes=tuple(sorted(issues)),
            )
        )
    return units or failed_document_unit()
