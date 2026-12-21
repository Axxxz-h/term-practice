"""Local image OCR for course materials.

The OCR engine (RapidOCR + ONNX Runtime) runs fully offline on the local
machine.  Recognition is intentionally conservative: low-confidence or empty
results are rejected so noisy OCR text never leaks into exam generation.
"""

from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass
from io import BytesIO
from statistics import median

from PIL import Image, ImageOps, ImageStat

logger = logging.getLogger(__name__)

ENGINE_NAME = "rapidocr"
MIN_LINE_SCORE = 0.5
MIN_AVG_SCORE = 0.62
MIN_COMPACT_CHARS = 1
MAX_INPUT_PIXELS = 40_000_000
MAX_PROCESS_LONG_SIDE = 3400

_engine = None
_engine_error: Exception | None = None
_engine_lock = threading.Lock()
_infer_lock = threading.Lock()

_PUNCTUATION_ONLY = re.compile(r"^[\W_]+$", re.UNICODE)
_SPACE_AFTER = re.compile(r"[A-Za-z0-9)\]%]$")
_SPACE_BEFORE = re.compile(r"^[A-Za-z0-9(\[]")
_NO_SPACE_BEFORE = set("，。、；：！？）》」』】,.!?;:)]}%”’]")
_NO_SPACE_AFTER = set("（《「『【([{“‘")


@dataclass(frozen=True)
class OcrOutcome:
    text: str = ""
    lines: int = 0
    avg_score: float = 0.0
    accepted: bool = False
    reason: str = ""


def _get_engine():
    global _engine, _engine_error
    if _engine is not None:
        return _engine
    if _engine_error is not None:
        raise RuntimeError("OCR engine is unavailable") from _engine_error
    with _engine_lock:
        if _engine is not None:
            return _engine
        if _engine_error is not None:
            raise RuntimeError("OCR engine is unavailable") from _engine_error
        try:
            logging.getLogger("RapidOCR").setLevel(logging.WARNING)
            from rapidocr import RapidOCR

            _engine = RapidOCR()
        except Exception as error:
            _engine_error = error
            logger.warning("Local OCR engine could not be initialized", exc_info=True)
            raise RuntimeError("OCR engine is unavailable") from error
        return _engine


def reset_ocr_engine_for_tests() -> None:
    global _engine, _engine_error
    with _engine_lock:
        _engine = None
        _engine_error = None


def load_image(content: bytes) -> Image.Image | None:
    """Decode an image safely; return ``None`` for unsupported/corrupt images."""
    try:
        with Image.open(BytesIO(content)) as opened:
            width, height = opened.size
            if width <= 0 or height <= 0 or width * height > MAX_INPUT_PIXELS:
                return None
            opened.seek(0)
            return opened.copy()
    except Exception:  # noqa: BLE001 - Pillow raises format-specific errors
        return None


def is_significant_image(image: Image.Image) -> bool:
    """Ignore tiny decorative icons/logos while keeping real diagrams and scans."""
    width, height = image.size
    return width >= 80 and height >= 24 and width * height >= 8_000


def _flatten_to_rgb(image: Image.Image) -> Image.Image:
    image = ImageOps.exif_transpose(image)
    if image.mode in {"RGBA", "LA"} or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, "white")
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    if image.mode != "RGB":
        return image.convert("RGB")
    return image


def _prepare_image(image: Image.Image) -> Image.Image:
    prepared = _flatten_to_rgb(image)
    width, height = prepared.size
    long_side = max(width, height)
    scale = 1.0
    if long_side < 1600:
        scale = min(2.5, 1600 / long_side)
        if scale < 1.15:
            scale = 1.0
    if long_side > MAX_PROCESS_LONG_SIDE:
        scale = MAX_PROCESS_LONG_SIDE / long_side
    if scale != 1.0:
        prepared = prepared.resize(
            (max(1, round(width * scale)), max(1, round(height * scale))),
            Image.Resampling.LANCZOS,
        )
    return prepared


def _join_fragments(left: str, right: str) -> str:
    if not left:
        return right
    if not right:
        return left
    if right[0] in _NO_SPACE_BEFORE or left[-1] in _NO_SPACE_AFTER:
        return left + right
    if _SPACE_AFTER.search(left) and _SPACE_BEFORE.search(right):
        return f"{left} {right}"
    return left + right


def _clean_fragment(text: object) -> str:
    return " ".join(str(text).replace("\x00", " ").split())


def _reading_order(txts: tuple | list, scores: tuple | list, boxes: object) -> list[tuple[str, float]]:
    items: list[dict[str, object]] = []
    try:
        box_list = list(boxes) if boxes is not None else []
    except TypeError:
        box_list = []
    for index, raw_text in enumerate(txts or []):
        text = _clean_fragment(raw_text)
        if not text:
            continue
        try:
            score = float(scores[index]) if scores is not None and index < len(scores) else 0.0
        except (TypeError, ValueError):
            score = 0.0
        if score < MIN_LINE_SCORE:
            continue
        x_values: list[float] = []
        y_values: list[float] = []
        if index < len(box_list):
            try:
                for point in box_list[index]:
                    x_values.append(float(point[0]))
                    y_values.append(float(point[1]))
            except (TypeError, ValueError, IndexError):
                x_values, y_values = [], []
        if x_values and y_values:
            min_x, max_x = min(x_values), max(x_values)
            min_y, max_y = min(y_values), max(y_values)
        else:
            min_x, max_x = 0.0, 0.0
            min_y = max_y = float(index)
        items.append(
            {
                "text": text,
                "score": score,
                "min_x": min_x,
                "max_x": max_x,
                "min_y": min_y,
                "max_y": max_y,
                "cy": (min_y + max_y) / 2,
                "h": max(1.0, max_y - min_y),
            }
        )
    if not items:
        return []
    line_height = median(float(item["h"]) for item in items)
    row_threshold = max(10.0, line_height * 0.55)
    items.sort(key=lambda item: (float(item["cy"]), float(item["min_x"])))
    rows: list[dict[str, object]] = []
    for item in items:
        placed = False
        if rows:
            last = rows[-1]
            last_center = float(last["cy"])
            # Prefer comparing against the row's running average; fall back to the
            # vertically closest row above when boxes are slightly tilted.
            if abs(float(item["cy"]) - last_center) <= row_threshold:
                members = last["items"]
                assert isinstance(members, list)
                members.append(item)
                last["cy"] = sum(float(member["cy"]) for member in members) / len(members)
                placed = True
        if not placed:
            rows.append({"cy": float(item["cy"]), "items": [item]})
    result: list[tuple[str, float]] = []
    for row in rows:
        members = row["items"]
        assert isinstance(members, list)
        members.sort(key=lambda item: float(item["min_x"]))
        line = ""
        weighted_score = 0.0
        weight = 0
        for member in members:
            fragment = str(member["text"])
            line = _join_fragments(line, fragment)
            fragment_weight = max(1, len(re.sub(r"\s+", "", fragment)))
            weighted_score += float(member["score"]) * fragment_weight
            weight += fragment_weight
        if line.strip():
            result.append((line, weighted_score / weight if weight else 0.0))
    return result


def _score_outcome(lines: list[tuple[str, float]]) -> tuple[str, int, float, bool]:
    if not lines:
        return "", 0, 0.0, False
    text = "\n".join(line for line, _score in lines).strip()
    compact = re.sub(r"\s+", "", text)
    total_weight = sum(max(1, len(re.sub(r"\s+", "", line))) for line, _score in lines)
    weighted = sum(
        score * max(1, len(re.sub(r"\s+", "", line))) for line, score in lines
    ) / max(1, total_weight)
    avg_score = round(weighted, 4)
    accepted = (
        bool(compact)
        and not bool(_PUNCTUATION_ONLY.match(compact))
        and len(compact) >= MIN_COMPACT_CHARS
        and avg_score >= MIN_AVG_SCORE
    )
    return text, len(lines), avg_score, accepted


def _run_engine(engine, image: Image.Image) -> OcrOutcome:
    try:
        with _infer_lock:
            result = engine(image)
    except Exception:
        logger.warning("Local OCR inference failed for one image", exc_info=True)
        return OcrOutcome(reason="inference_failed")
    lines = _reading_order(
        getattr(result, "txts", None) or (),
        getattr(result, "scores", None) or (),
        getattr(result, "boxes", None),
    )
    text, line_count, avg_score, accepted = _score_outcome(lines)
    return OcrOutcome(
        text=text,
        lines=line_count,
        avg_score=avg_score,
        accepted=accepted,
        reason="" if accepted else ("low_confidence" if text else "no_text"),
    )


def _quality(outcome: OcrOutcome) -> tuple[object, ...]:
    compact_length = len(re.sub(r"\s+", "", outcome.text))
    return (
        outcome.accepted,
        round(outcome.avg_score * min(1.0, compact_length / 10.0), 4),
        outcome.avg_score,
        compact_length,
    )


def recognize_pil_image(image: Image.Image) -> OcrOutcome:
    """OCR a PIL image with upscaling and contrast/dark-mode fallbacks."""
    try:
        prepared = _prepare_image(image)
    except Exception:  # noqa: BLE001
        return OcrOutcome(reason="invalid_image")
    try:
        engine = _get_engine()
    except RuntimeError:
        return OcrOutcome(reason="engine_unavailable")

    best = _run_engine(engine, prepared)
    if best.accepted and best.avg_score >= 0.86:
        return best

    grayscale = prepared.convert("L")
    mean_luminance = float(ImageStat.Stat(grayscale).mean[0])
    candidates: list[Image.Image] = []
    if mean_luminance < 115:
        candidates.append(ImageOps.invert(prepared))
    else:
        candidates.append(ImageOps.autocontrast(prepared, cutoff=1))
    # Very dark scans can still fail inversion; a gentle autocontrast pass helps
    # photos of whiteboards and screenshots with low contrast.
    if mean_luminance < 135:
        candidates.append(ImageOps.autocontrast(ImageOps.invert(prepared), cutoff=1))
    for candidate in candidates:
        outcome = _run_engine(engine, candidate)
        if _quality(outcome) > _quality(best):
            best = outcome
        if best.accepted and best.avg_score >= 0.86:
            break
    return best


def recognize_image_bytes(content: bytes) -> OcrOutcome | None:
    """Decode and OCR image bytes; ``None`` means the image itself is invalid."""
    image = load_image(content)
    if image is None:
        return None
    if not is_significant_image(image):
        # Tiny images are decorative; report too_small so callers can ignore them.
        return OcrOutcome(reason="too_small")
    return recognize_pil_image(image)


def ocr_metadata(outcome: OcrOutcome, *, recognized_images: int, failed_images: int = 0) -> dict:
    return {
        "engine": ENGINE_NAME,
        "images": recognized_images + failed_images,
        "recognized_images": recognized_images,
        "failed_images": failed_images,
        "lines": outcome.lines,
        "avg_score": outcome.avg_score,
    }