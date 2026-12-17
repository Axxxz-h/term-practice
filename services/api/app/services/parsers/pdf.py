from pypdf import PdfReader

from app.domain.source_chunk import ParserErrorCode
from app.services.parsers.common import ParsedSourceUnit, buffer_bytes, failed_document_unit


def parse_pdf(content: bytes) -> list[ParsedSourceUnit]:
    try:
        reader = PdfReader(buffer_bytes(content), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            return failed_document_unit()
    except Exception:  # noqa: BLE001 - parser libraries expose multiple format-specific failures.
        return failed_document_unit()

    units: list[ParsedSourceUnit] = []
    for page_number, page in enumerate(reader.pages, start=1):
        try:
            text = (page.extract_text() or "").strip()
            has_images = bool(page.images)
            errors: list[str] = []
            if has_images:
                errors.append(ParserErrorCode.UNREADABLE_IMAGE.value)
            if not text.strip() and not has_images:
                errors.append(ParserErrorCode.EMPTY_PAGE.value)
            state = "parsed" if text.strip() and not errors else "needs_confirmation"
            units.append(
                ParsedSourceUnit(
                    unit_key=f"page:{page_number}",
                    text=text,
                    location={"page": page_number, "char_start": 0, "char_end": len(text)},
                    status=state,
                    error_codes=tuple(errors),
                )
            )
        except Exception:  # noqa: BLE001 - isolate a damaged page and preserve other pages.
            units.append(
                ParsedSourceUnit(
                    unit_key=f"page:{page_number}",
                    text="",
                    location={"page": page_number},
                    status="failed",
                    error_codes=(ParserErrorCode.UNIT_PARSE_FAILED.value,),
                )
            )
    return units or failed_document_unit()
