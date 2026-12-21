from __future__ import annotations

import logging
import re
from contextlib import suppress

from pypdf import PdfReader

from app.domain.source_chunk import ParserErrorCode
from app.services.parsers.common import ParsedSourceUnit, buffer_bytes, failed_document_unit
from app.services.parsers.image_ocr import (
    OcrOutcome,
    is_significant_image,
    load_image,
    ocr_metadata,
    recognize_image_bytes,
    recognize_pil_image,
)

logger = logging.getLogger(__name__)

try:  # PDF page rasterization is optional at import time for graceful degradation.
    import pypdfium2 as pdfium
except Exception:  # noqa: BLE001 - native library loading may fail on unusual systems
    pdfium = None

FULL_PAGE_OCR_TEXT_THRESHOLD = 80
FULL_PAGE_RENDER_SCALE = 2.2


def _open_renderer(content: bytes):
    if pdfium is None:
        return None
    try:
        return pdfium.PdfDocument(content)
    except Exception:  # noqa: BLE001 - encrypted/broken PDF falls back to embedded OCR
        return None


def _render_page(document, page_index: int):
    if document is None:
        return None
    page = None
    bitmap = None
    try:
        page = document[page_index]
        bitmap = page.render(scale=FULL_PAGE_RENDER_SCALE)
        return bitmap.to_pil().copy()
    except Exception:
        logger.warning("Could not rasterize PDF page %s for OCR", page_index + 1, exc_info=True)
        return None
    finally:
        if bitmap is not None:
            with suppress(Exception):
                bitmap.close()
        if page is not None:
            with suppress(Exception):
                page.close()


def _compact(text: str) -> str:
    return re.sub(r"[\W_]+", "", text, flags=re.UNICODE).casefold()


def _remove_native_duplicate_lines(native_text: str, ocr_text: str) -> str:
    """Drop OCR lines that merely repeat text already extracted natively."""
    native_keys = {
        _compact(line)
        for line in native_text.splitlines()
        if len(_compact(line)) >= 3
    }
    kept: list[str] = []
    for line in ocr_text.splitlines():
        key = _compact(line)
        if key and key in native_keys:
            continue
        kept.append(line)
    return "\n".join(kept)


def _image_blob(image_file) -> bytes | None:
    try:
        data = image_file.data
    except Exception:  # noqa: BLE001 - pypdf image decoding can fail per image
        return None
    if isinstance(data, (bytes, bytearray)) and data:
        return bytes(data)
    return None


def _embedded_images_are_only_decorative(images: list) -> bool:
    """Return True when every embedded image is tiny; unknown formats stay significant."""
    saw_image = False
    for image_file in images:
        blob = _image_blob(image_file)
        if blob is None:
            return False
        decoded = load_image(blob)
        if decoded is None:
            return False
        saw_image = True
        if is_significant_image(decoded):
            return False
    return saw_image


def _ocr_embedded_images(images: list) -> tuple[list[str], int, int, int, float]:
    texts: list[str] = []
    recognized = 0
    failed = 0
    lines = 0
    weighted_score = 0.0
    weight = 0
    for image_file in images:
        blob = _image_blob(image_file)
        if blob is None:
            failed += 1
            continue
        outcome = recognize_image_bytes(blob)
        if outcome is None:
            failed += 1
            continue
        if outcome.reason == "too_small":
            continue
        if outcome.accepted:
            texts.append(outcome.text)
            recognized += 1
            lines += outcome.lines
            image_weight = max(1, len(_compact(outcome.text)))
            weighted_score += outcome.avg_score * image_weight
            weight += image_weight
        else:
            failed += 1
    avg_score = round(weighted_score / weight, 4) if weight else 0.0
    return texts, recognized, failed, lines, avg_score


def _page_ocr_info(recognized: int, failed: int, lines: int, avg_score: float, *, full_page: bool) -> dict:
    metadata = ocr_metadata(
        OcrOutcome(avg_score=avg_score, lines=lines),
        recognized_images=recognized,
        failed_images=failed,
    )
    metadata["full_page"] = full_page
    return metadata


def parse_pdf(content: bytes) -> list[ParsedSourceUnit]:
    try:
        reader = PdfReader(buffer_bytes(content), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            return failed_document_unit()
    except Exception:  # noqa: BLE001 - parser libraries expose multiple format-specific failures.
        return failed_document_unit()

    renderer = _open_renderer(content)
    units: list[ParsedSourceUnit] = []
    try:
        for page_number, page in enumerate(reader.pages, start=1):
            try:
                text = (page.extract_text() or "").strip()
                try:
                    embedded_images = list(page.images)
                except Exception:  # noqa: BLE001 - broken image resources are treated as missing
                    embedded_images = []
                has_images = bool(embedded_images)

                errors: list[str] = []
                ocr_texts: list[str] = []
                recognized = 0
                failed = 0
                ocr_lines = 0
                ocr_score = 0.0
                full_page = False

                if len(text) < FULL_PAGE_OCR_TEXT_THRESHOLD and (has_images or not text):
                    page_image = _render_page(renderer, page_number - 1)
                    outcome = (
                        OcrOutcome(reason="render_unavailable")
                        if page_image is None
                        else recognize_pil_image(page_image)
                    )
                    if outcome.accepted:
                        extra = _remove_native_duplicate_lines(text, outcome.text)
                        if extra:
                            ocr_texts.append(extra)
                        recognized = 1
                        ocr_lines = outcome.lines
                        ocr_score = outcome.avg_score
                        full_page = True
                    elif has_images:
                        texts, recognized, failed, ocr_lines, ocr_score = _ocr_embedded_images(
                            embedded_images
                        )
                        ocr_texts.extend(texts)
                        if failed or (
                            recognized == 0
                            and not _embedded_images_are_only_decorative(embedded_images)
                        ):
                            failed = max(failed, 1)
                            errors.append(ParserErrorCode.UNREADABLE_IMAGE.value)
                    elif not text:
                        errors.append(ParserErrorCode.EMPTY_PAGE.value)
                elif has_images:
                    texts, recognized, failed, ocr_lines, ocr_score = _ocr_embedded_images(
                        embedded_images
                    )
                    ocr_texts.extend(texts)
                    if failed:
                        errors.append(ParserErrorCode.UNREADABLE_IMAGE.value)

                combined = "\n".join(part for part in [text, *ocr_texts] if part.strip()).strip()
                if not combined and not errors:
                    errors.append(ParserErrorCode.EMPTY_PAGE.value)
                state = "parsed" if combined and not errors else "needs_confirmation"
                location: dict[str, object] = {
                    "page": page_number,
                    "char_start": 0,
                    "char_end": len(combined),
                }
                if recognized:
                    location["ocr"] = _page_ocr_info(
                        recognized, failed, ocr_lines, ocr_score, full_page=full_page
                    )
                units.append(
                    ParsedSourceUnit(
                        unit_key=f"page:{page_number}",
                        text=combined,
                        location=location,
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
    finally:
        if renderer is not None:
            with suppress(Exception):
                renderer.close()
    return units or failed_document_unit()