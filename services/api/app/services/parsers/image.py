from __future__ import annotations

from app.domain.source_chunk import ParserErrorCode
from app.services.parsers.common import ParsedSourceUnit, failed_document_unit
from app.services.parsers.image_ocr import (
    is_significant_image,
    load_image,
    ocr_metadata,
    recognize_pil_image,
)


def parse_image(content: bytes) -> list[ParsedSourceUnit]:
    """OCR a standalone image material (PNG/JPEG/WebP) into one source unit."""
    image = load_image(content)
    if image is None:
        return failed_document_unit()
    base_location: dict[str, object] = {"page": 1, "image": True}
    if not is_significant_image(image):
        return [
            ParsedSourceUnit(
                unit_key="image:1",
                text="",
                location=base_location,
                status="needs_confirmation",
                error_codes=(ParserErrorCode.UNREADABLE_IMAGE.value,),
            )
        ]
    outcome = recognize_pil_image(image)
    if not outcome.accepted:
        return [
            ParsedSourceUnit(
                unit_key="image:1",
                text="",
                location=base_location,
                status="needs_confirmation",
                error_codes=(ParserErrorCode.UNREADABLE_IMAGE.value,),
            )
        ]
    location = {
        **base_location,
        "char_start": 0,
        "char_end": len(outcome.text),
        "ocr": ocr_metadata(outcome, recognized_images=1, failed_images=0),
    }
    return [
        ParsedSourceUnit(
            unit_key="image:1",
            text=outcome.text,
            location=location,
            status="parsed",
        )
    ]