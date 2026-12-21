from __future__ import annotations

import hashlib
import re

from docx import Document
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.domain.source_chunk import ParserErrorCode
from app.services.parsers.common import ParsedSourceUnit, buffer_bytes, failed_document_unit
from app.services.parsers.image_ocr import OcrOutcome, ocr_metadata, recognize_image_bytes

_HEADING = re.compile(r"^(?:heading|标题)\s*(\d+)$", re.IGNORECASE)
_BLIP = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
_EMBED = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
_LINK = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}link"
_VML_IMAGEDATA = "{urn:schemas-microsoft-com:vml}imagedata"
_REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_DRAWING = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}drawing"


def _image_relationship_ids(element) -> list[str]:
    rids: list[str] = []
    seen: set[str] = set()
    for blip in element.iter(_BLIP):
        rid = blip.get(_EMBED) or blip.get(_LINK)
        if rid and rid not in seen:
            seen.add(rid)
            rids.append(rid)
    for image_data in element.iter(_VML_IMAGEDATA):
        rid = image_data.get(_REL_ID)
        if rid and rid not in seen:
            seen.add(rid)
            rids.append(rid)
    return rids


def _ocr_element_images(
    document,
    element,
    ocr_cache: dict[str, OcrOutcome | None],
) -> tuple[list[str], int, int, int, float, int, bool]:
    """OCR inline/floating images attached to an XML block.

    Returns ``(texts, recognized, failed, lines, weighted_score, score_weight, has_drawing)``.
    """
    has_drawing = next(element.iter(_DRAWING), None) is not None
    texts: list[str] = []
    recognized = 0
    failed = 0
    lines = 0
    weighted_score = 0.0
    score_weight = 0
    rids = _image_relationship_ids(element)
    if has_drawing and not rids:
        # SmartArt, charts, or unsupported embedded objects without an image blip.
        return texts, recognized, 1, lines, weighted_score, score_weight, has_drawing

    related_parts = document.part.related_parts
    for rid in rids:
        part = related_parts.get(rid)
        blob = getattr(part, "blob", None)
        if not isinstance(blob, (bytes, bytearray)) or not blob:
            failed += 1
            continue
        cache_key = hashlib.sha1(bytes(blob)).hexdigest()
        if cache_key not in ocr_cache:
            ocr_cache[cache_key] = recognize_image_bytes(bytes(blob))
        outcome = ocr_cache[cache_key]
        if outcome is None:
            failed += 1
            continue
        if outcome.reason == "too_small":
            continue
        if outcome.accepted:
            texts.append(outcome.text)
            recognized += 1
            lines += outcome.lines
            weight = max(1, len("".join(outcome.text.split())))
            weighted_score += outcome.avg_score * weight
            score_weight += weight
        else:
            failed += 1
    return texts, recognized, failed, lines, weighted_score, score_weight, has_drawing


def _attach_ocr(
    base_text: str,
    texts: list[str],
    recognized: int,
    failed: int,
    lines: int,
    weighted_score: float,
    score_weight: int,
) -> tuple[str, dict | None]:
    combined = "\n".join(part for part in [base_text, *texts] if part.strip()).strip()
    metadata = None
    if recognized:
        metadata = ocr_metadata(
            OcrOutcome(
                lines=lines,
                avg_score=round(weighted_score / score_weight, 4) if score_weight else 0.0,
            ),
            recognized_images=recognized,
            failed_images=failed,
        )
    return combined, metadata


def parse_docx(content: bytes) -> list[ParsedSourceUnit]:
    try:
        document = Document(buffer_bytes(content))
    except Exception:  # noqa: BLE001 - malformed office packages raise library-specific errors.
        return failed_document_unit()

    units: list[ParsedSourceUnit] = []
    ocr_cache: dict[str, OcrOutcome | None] = {}
    heading_path: list[str] = []
    paragraph_number = 0
    table_number = 0
    for block in document.element.body.iterchildren():
        if isinstance(block, CT_P):
            paragraph_number += 1
            paragraph = Paragraph(block, document)
            text = paragraph.text.strip()
            style_name = paragraph.style.name if paragraph.style is not None else ""
            match = _HEADING.match(style_name)
            if match and text:
                level = max(1, int(match.group(1)))
                heading_path = heading_path[: level - 1] + [text]

            xml = paragraph._p.xml
            errors: list[str] = []
            if "<m:oMath" in xml or "<m:oMathPara" in xml:
                errors.append(ParserErrorCode.UNREADABLE_FORMULA.value)

            ocr_texts, recognized, failed, lines, weighted, score_weight, _ = _ocr_element_images(
                document, paragraph._p, ocr_cache
            )
            if failed:
                errors.append(ParserErrorCode.UNREADABLE_IMAGE.value)
            combined, ocr_info = _attach_ocr(
                text,
                ocr_texts,
                recognized,
                failed,
                lines,
                weighted,
                score_weight,
            )
            if not combined and not errors:
                continue
            location: dict[str, object] = {
                "paragraph": paragraph_number,
                "heading_path": list(heading_path),
            }
            if ocr_info:
                location["ocr"] = ocr_info
            units.append(
                ParsedSourceUnit(
                    unit_key=f"paragraph:{paragraph_number}",
                    text=combined,
                    location=location,
                    status="parsed" if combined and not errors else "needs_confirmation",
                    error_codes=tuple(errors),
                )
            )
        elif isinstance(block, CT_Tbl):
            table_number += 1
            table = Table(block, document)
            for row_number, row in enumerate(table.rows, start=1):
                seen_cells: set[int] = set()
                for cell_number, cell in enumerate(row.cells, start=1):
                    cell_identity = id(cell._tc)
                    if cell_identity in seen_cells:
                        continue
                    seen_cells.add(cell_identity)
                    text = "\n".join(
                        paragraph.text.strip()
                        for paragraph in cell.paragraphs
                        if paragraph.text.strip()
                    )
                    xml = cell._tc.xml
                    errors: list[str] = []
                    if "<m:oMath" in xml or "<m:oMathPara" in xml:
                        errors.append(ParserErrorCode.UNREADABLE_FORMULA.value)
                    ocr_texts, recognized, failed, lines, weighted, score_weight, _ = (
                        _ocr_element_images(document, cell._tc, ocr_cache)
                    )
                    if failed:
                        errors.append(ParserErrorCode.UNREADABLE_IMAGE.value)
                    combined, ocr_info = _attach_ocr(
                        text,
                        ocr_texts,
                        recognized,
                        failed,
                        lines,
                        weighted,
                        score_weight,
                    )
                    if not combined and not errors:
                        continue
                    location = {
                        "table": table_number,
                        "row": row_number,
                        "cell": cell_number,
                        "heading_path": list(heading_path),
                    }
                    if ocr_info:
                        location["ocr"] = ocr_info
                    units.append(
                        ParsedSourceUnit(
                            unit_key=f"table:{table_number}:row:{row_number}:cell:{cell_number}",
                            text=combined,
                            location=location,
                            status="parsed" if combined and not errors else "needs_confirmation",
                            error_codes=tuple(errors),
                        )
                    )
    return units or [
        ParsedSourceUnit(
            unit_key="document",
            text="",
            location={"document": True},
            status="needs_confirmation",
            error_codes=(ParserErrorCode.EMPTY_SOURCE.value,),
        )
    ]