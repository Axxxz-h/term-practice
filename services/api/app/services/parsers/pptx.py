from __future__ import annotations

import logging
from contextlib import suppress

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from app.domain.source_chunk import ParserErrorCode
from app.services.parsers.common import ParsedSourceUnit, buffer_bytes, failed_document_unit
from app.services.parsers.image_ocr import OcrOutcome, ocr_metadata, recognize_image_bytes

logger = logging.getLogger(__name__)


def _iter_shapes(shapes):
    """Yield shapes recursively so pictures inside group shapes are not missed."""
    for shape in shapes:
        yield shape
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            children = ()
            try:
                children = tuple(shape.shapes)
            except Exception:
                logger.debug("Could not read a group shape's children", exc_info=True)
            yield from _iter_shapes(children)


def _format_number(value: object) -> str:
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return f"{value:.4g}"
    return str(value)


def _extract_chart_text(shape) -> str:
    """Read chart title, categories and series values so charts are not blind spots."""
    try:
        chart = shape.chart
    except Exception:  # noqa: BLE001
        return ""
    lines: list[str] = []
    with suppress(Exception):
        if chart.has_title and chart.chart_title.has_text_frame:
            title = chart.chart_title.text_frame.text.strip()
            if title:
                lines.append(f"图表：{title}")
    plots = []
    with suppress(Exception):
        plots = list(chart.plots)
    for plot in plots:
        with suppress(Exception):
            categories = [str(getattr(item, "label", item)).strip() for item in plot.categories]
            categories = [item for item in categories if item]
            if categories and not any(line.startswith("类别：") for line in lines):
                lines.append("类别：" + " | ".join(categories))
        series_list = []
        with suppress(Exception):
            series_list = list(plot.series)
        for series in series_list:
            name = ""
            values: list[str] = []
            with suppress(Exception):
                name = str(series.name or "").strip()
                values = [
                    _format_number(value)
                    for value in series.values
                    if value is not None
                ]
            if name or values:
                prefix = f"系列 {name}：" if name else "系列："
                lines.append(prefix + ", ".join(values))
    return "\n".join(lines)


def _is_picture_shape(shape) -> bool:
    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
        return True
    try:
        return getattr(shape, "image", None) is not None
    except Exception:  # noqa: BLE001 - non-picture shapes may raise on image access
        return False


def _picture_ocr(shape, cache: dict[str, OcrOutcome | None]) -> tuple[str, bool, OcrOutcome]:
    try:
        picture = shape.image
        blob = picture.blob
        cache_key = getattr(picture, "sha1", "") or str(hash(blob))
    except Exception:  # noqa: BLE001 - linked or unsupported pictures
        return "", True, OcrOutcome(reason="invalid_image")
    if cache_key not in cache:
        cache[cache_key] = recognize_image_bytes(blob)
    outcome = cache[cache_key]
    if outcome is None:
        return "", True, OcrOutcome(reason="invalid_image")
    if outcome.reason == "too_small":
        return "", False, outcome
    if outcome.accepted:
        return outcome.text, False, outcome
    return "", True, outcome


def parse_pptx(content: bytes) -> list[ParsedSourceUnit]:
    try:
        presentation = Presentation(buffer_bytes(content))
    except Exception:  # noqa: BLE001 - malformed office packages raise library-specific errors.
        return failed_document_unit()

    units: list[ParsedSourceUnit] = []
    ocr_cache: dict[str, OcrOutcome | None] = {}
    for slide_number, slide in enumerate(presentation.slides, start=1):
        title_shape = slide.shapes.title
        title = title_shape.text.strip() if title_shape is not None else ""
        texts: list[str] = []
        issues: set[str] = set()
        recognized_images = 0
        failed_images = 0
        ocr_lines = 0
        weighted_score = 0.0
        score_weight = 0
        for shape in _iter_shapes(slide.shapes):
            if getattr(shape, "has_text_frame", False):
                text = shape.text.strip()
                if text:
                    texts.append(text)
            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    values = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                    if values:
                        texts.append(" | ".join(values))
            if _is_picture_shape(shape):
                ocr_text, failed, outcome = _picture_ocr(shape, ocr_cache)
                if ocr_text:
                    texts.append(ocr_text)
                    recognized_images += 1
                    ocr_lines += outcome.lines
                    weight = max(1, len("".join(ocr_text.split())))
                    weighted_score += outcome.avg_score * weight
                    score_weight += weight
                if failed:
                    failed_images += 1
                    issues.add(ParserErrorCode.UNREADABLE_IMAGE.value)
            if getattr(shape, "has_chart", False):
                chart_text = _extract_chart_text(shape)
                if chart_text:
                    texts.append(chart_text)
                else:
                    issues.add(ParserErrorCode.UNREADABLE_CHART.value)

        text = "\n".join(texts)
        if not text.strip() and not issues:
            issues.add(ParserErrorCode.EMPTY_SOURCE.value)
        location: dict[str, object] = {"slide": slide_number, "title": title}
        if recognized_images:
            location["ocr"] = ocr_metadata(
                OcrOutcome(
                    lines=ocr_lines,
                    avg_score=round(weighted_score / score_weight, 4) if score_weight else 0.0,
                ),
                recognized_images=recognized_images,
                failed_images=failed_images,
            )
        units.append(
            ParsedSourceUnit(
                unit_key=f"slide:{slide_number}",
                text=text,
                location=location,
                status="parsed" if text.strip() and not issues else "needs_confirmation",
                error_codes=tuple(sorted(issues)),
            )
        )
    return units or failed_document_unit()