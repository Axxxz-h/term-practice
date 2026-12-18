import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from app.domain.grading import grade_numeric_answer, grade_objective_answer


@dataclass(frozen=True)
class Score:
    points_awarded: Decimal
    max_points: Decimal
    status: str = "graded"
    feedback: str = ""


def grade_objective(
    control: str,
    answer: Any,
    correct: Any,
    points: str,
    *,
    expected_unit: str | None = None,
    tolerance: str | Decimal | None = None,
) -> Score:
    max_points = Decimal(str(points))
    if control in {"single_choice", "multi_select", "true_false"}:
        awarded = grade_objective_answer(control, answer, correct, max_points)
        return Score(awarded, max_points)
    if control == "numeric_text":
        if isinstance(correct, dict):
            expected = _numeric_payload(correct)
            if expected is None:
                return Score(
                    Decimal(0), max_points, "needs_review", "缺少可信的参考数值、单位或容差。"
                )
            expected_value, expected_unit, tolerance_value = expected
        else:
            expected_value = str(correct) if isinstance(correct, (str, int, float, Decimal)) else ""
            try:
                tolerance_value = (
                    Decimal(str(tolerance)) if tolerance is not None else Decimal("NaN")
                )
            except (InvalidOperation, ValueError):
                tolerance_value = Decimal("NaN")
        actual = _numeric_answer(answer, expected_unit)
        try:
            expected_decimal = Decimal(expected_value)
        except (InvalidOperation, ValueError):
            expected_decimal = Decimal("NaN")
        if (
            actual is None
            or not expected_unit
            or not tolerance_value.is_finite()
            or not expected_decimal.is_finite()
        ):
            return Score(
                Decimal(0),
                max_points,
                "needs_review",
                "数值题缺少可验证的数值或单位，需要量表复核。",
            )
        awarded = grade_numeric_answer(
            actual[0], actual[1], expected_decimal, expected_unit, tolerance_value, max_points
        )
        if awarded is None:
            return Score(
                Decimal(0), max_points, "needs_review", "单位或容差无法可靠匹配，需要量表复核。"
            )
        return Score(awarded, max_points)
    return Score(Decimal(0), max_points, "needs_review", "该题需要评分量表或人工复核。")


def _numeric_payload(value: Any) -> tuple[str, str, Decimal] | None:
    if not isinstance(value, dict):
        return None
    raw_value = value.get("value")
    unit = value.get("unit")
    raw_tolerance = value.get("tolerance", "0")
    if not isinstance(raw_value, (str, int, float, Decimal)) or not isinstance(unit, str):
        return None
    try:
        tolerance = Decimal(str(raw_tolerance))
    except (InvalidOperation, ValueError):
        return None
    if not tolerance.is_finite() or tolerance < 0:
        return None
    return str(raw_value), unit, tolerance


def _numeric_answer(value: Any, expected_unit: str | None) -> tuple[str, str] | None:
    if isinstance(value, dict):
        raw_value = value.get("value")
        unit = value.get("unit")
        if isinstance(raw_value, (str, int, float, Decimal)) and isinstance(unit, str):
            return str(raw_value), unit
        return None
    if not isinstance(value, str) or not expected_unit:
        return None
    match = re.fullmatch(
        r"\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([^\d\s].*?)\s*",
        value,
    )
    if match is None:
        return None
    return match.group(1), match.group(2).strip()
