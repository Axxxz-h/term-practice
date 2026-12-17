from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from enum import StrEnum


class BlueprintControl(StrEnum):
    SINGLE_CHOICE = "single_choice"
    MULTI_SELECT = "multi_select"
    TRUE_FALSE = "true_false"
    SHORT_TEXT = "short_text"
    LONG_TEXT = "long_text"
    NUMERIC_TEXT = "numeric_text"


class ScoringMode(StrEnum):
    AUTOMATIC = "automatic"
    RUBRIC = "rubric"


OBJECTIVE_CONTROLS = frozenset(
    {
        BlueprintControl.SINGLE_CHOICE.value,
        BlueprintControl.MULTI_SELECT.value,
        BlueprintControl.TRUE_FALSE.value,
    }
)
AVAILABLE_CONTROLS = frozenset(control.value for control in BlueprintControl)
AVAILABLE_SCORING_MODES = frozenset(mode.value for mode in ScoringMode)


def default_scoring_mode(control: str) -> str:
    if control == BlueprintControl.LONG_TEXT.value:
        return ScoringMode.RUBRIC.value
    return ScoringMode.AUTOMATIC.value


def grade_objective_answer(
    control: str,
    selected: str | bool | Sequence[str],
    correct: str | bool | Sequence[str],
    points: Decimal,
) -> Decimal:
    """Apply exact-match grading for the supported objective answer controls."""
    if not points.is_finite() or points < 0:
        raise ValueError("Points must be a finite nonnegative score")

    if control in {BlueprintControl.SINGLE_CHOICE.value, BlueprintControl.TRUE_FALSE.value}:
        matched = type(selected) is type(correct) and selected == correct
    elif control == BlueprintControl.MULTI_SELECT.value:
        matched = (
            isinstance(selected, Sequence)
            and not isinstance(selected, str)
            and isinstance(correct, Sequence)
            and not isinstance(correct, str)
            and set(selected) == set(correct)
        )
    else:
        raise ValueError("Control does not use objective exact-match grading")

    return points if matched else Decimal(0)


def grade_numeric_answer(
    value: str | Decimal,
    unit: str | None,
    expected_value: Decimal,
    expected_unit: str | None,
    tolerance: Decimal,
    points: Decimal,
) -> Decimal | None:
    """Return None when number or unit matching cannot be trusted and needs a rubric."""
    if (
        not expected_value.is_finite()
        or not tolerance.is_finite()
        or tolerance < 0
        or not points.is_finite()
        or points < 0
    ):
        return None
    if not unit or not expected_unit or unit.strip().casefold() != expected_unit.strip().casefold():
        return None
    try:
        answer = value if isinstance(value, Decimal) else Decimal(value.strip())
    except (InvalidOperation, ValueError):
        return None
    if not answer.is_finite():
        return None
    return points if abs(answer - expected_value) <= tolerance else Decimal(0)
