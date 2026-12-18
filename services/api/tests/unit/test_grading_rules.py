from decimal import Decimal

from app.services.objective_grader import grade_objective


def test_objective_grading_uses_exact_match_and_zero_for_wrong_multi_select() -> None:
    assert grade_objective("single_choice", "A", "A", "2").points_awarded == Decimal(2)
    assert grade_objective("single_choice", "B", "A", "2").points_awarded == Decimal(0)
    assert grade_objective("multi_select", ["A"], ["A", "B"], "2").points_awarded == Decimal(0)
    assert grade_objective("multi_select", ["B", "A"], ["A", "B"], "2").points_awarded == Decimal(2)
    assert grade_objective("true_false", True, True, "1").points_awarded == Decimal(1)
    assert grade_objective("true_false", "true", True, "1").points_awarded == Decimal(0)


def test_numeric_grading_requires_matching_unit_and_declared_tolerance() -> None:
    expected = {"value": "10", "unit": "m", "tolerance": "0.02"}
    assert grade_objective("numeric_text", "9.99 m", expected, "2").points_awarded == Decimal(2)
    assert grade_objective("numeric_text", "9.99 cm", expected, "2").status == "needs_review"
    assert grade_objective("numeric_text", "10", expected, "2").status == "needs_review"
    assert grade_objective(
        "numeric_text", "9.99 m", "10", "2", expected_unit="m", tolerance="0.02"
    ).points_awarded == Decimal(2)
