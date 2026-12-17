from dataclasses import replace
from decimal import Decimal

from app.domain.blueprint import (
    BlueprintInput,
    BlueprintRowInput,
    RubricCriterionInput,
    calculate_exam_score,
    validate_blueprint,
)
from app.domain.grading import grade_numeric_answer, grade_objective_answer


def example_rows() -> tuple[BlueprintRowInput, ...]:
    return (
        BlueprintRowInput("单项选择", "single_choice", "automatic", 10, Decimal(2)),
        BlueprintRowInput("多项选择", "multi_select", "automatic", 5, Decimal(4)),
        BlueprintRowInput("判断", "true_false", "automatic", 10, Decimal(1)),
        BlueprintRowInput(
            "简答",
            "long_text",
            "rubric",
            4,
            Decimal(5),
            rubric_criteria=(RubricCriterionInput("核心采点", Decimal(5)),),
        ),
        BlueprintRowInput(
            "综合分析",
            "long_text",
            "rubric",
            2,
            Decimal(15),
            rubric_criteria=(
                RubricCriterionInput("结论", Decimal(5)),
                RubricCriterionInput("过程", Decimal(5)),
                RubricCriterionInput("依据", Decimal(5)),
            ),
        ),
    )


def example_blueprint(rows=None, target=Decimal(100)) -> BlueprintInput:
    return BlueprintInput(
        target_score=target,
        duration_minutes=90,
        rows=tuple(example_rows() if rows is None else rows),
    )


def test_default_example_blueprint_is_valid_and_reports_exact_scores_and_distribution() -> None:
    result = validate_blueprint(example_blueprint())

    assert result.valid
    assert result.calculated_total == Decimal(100)
    assert result.difference == Decimal(0)
    assert result.total_questions == 31
    assert [row.difficulty_counts for row in result.rows] == [
        (6, 3, 1),
        (3, 2, 0),
        (6, 3, 1),
        (3, 1, 0),
        (1, 1, 0),
    ]
    assert result.paper_difficulty_counts == (19, 10, 2)


def test_score_mismatch_reports_calculated_target_and_five_point_difference() -> None:
    last = replace(
        example_rows()[-1],
        points_per_question=Decimal("12.5"),
        rubric_criteria=(
            RubricCriterionInput("结论", Decimal(5)),
            RubricCriterionInput("过程", Decimal(5)),
            RubricCriterionInput("依据", Decimal("2.5")),
        ),
    )
    rows = example_rows()[:-1] + (last,)
    result = validate_blueprint(example_blueprint(rows, target=Decimal(100)))

    assert not result.valid
    assert result.calculated_total == Decimal(95)
    assert result.difference == Decimal(5)
    error = next(issue for issue in result.errors if issue.field == "target_score")
    assert "95" in error.message
    assert "100" in error.message
    assert "5" in error.message


def test_half_point_scores_are_exact_without_float_rounding() -> None:
    rows = (
        BlueprintRowInput("随堂题", "short_text", "automatic", 3, Decimal("0.5")),
        BlueprintRowInput("判断", "true_false", "automatic", 1, Decimal("0.5")),
    )

    assert calculate_exam_score(rows) == Decimal("2.0")


def test_score_share_uses_the_full_paper_total_for_every_row() -> None:
    rows = (
        BlueprintRowInput("单选", "single_choice", "automatic", 10, Decimal(2)),
        BlueprintRowInput("判断", "true_false", "automatic", 10, Decimal(8)),
    )
    result = validate_blueprint(example_blueprint(rows, target=Decimal(100)))

    assert [row.score_share_percent for row in result.rows] == [Decimal("20.00"), Decimal("80.00")]


def test_non_integer_counts_and_durations_are_reported_as_draft_errors() -> None:
    row = replace(example_rows()[0], question_count=2.5)  # type: ignore[arg-type]
    result = validate_blueprint(
        BlueprintInput(target_score=Decimal(4), duration_minutes=90.5, rows=(row,))  # type: ignore[arg-type]
    )

    assert not result.valid
    assert {issue.field for issue in result.errors} >= {
        "duration_minutes",
        "rows[0].question_count",
    }


def test_multi_select_and_true_false_use_exact_match_objective_grading() -> None:
    assert grade_objective_answer("multi_select", ["A"], ["A", "B"], Decimal(4)) == Decimal(0)
    assert grade_objective_answer("multi_select", ["A", "C"], ["A", "B"], Decimal(4)) == Decimal(0)
    assert grade_objective_answer("multi_select", ["B", "A"], ["A", "B"], Decimal(4)) == Decimal(4)
    assert grade_objective_answer("true_false", True, False, Decimal(1)) == Decimal(0)


def test_numeric_grading_requires_unit_and_applies_declared_tolerance() -> None:
    assert grade_numeric_answer("9.98", "m", Decimal(10), "m", Decimal("0.02"), Decimal(2)) == Decimal(2)
    assert grade_numeric_answer("9.97", "m", Decimal(10), "m", Decimal("0.02"), Decimal(2)) == Decimal(0)
    assert grade_numeric_answer("10", "cm", Decimal(10), "m", Decimal(0), Decimal(2)) is None
    assert grade_numeric_answer("ten", "m", Decimal(10), "m", Decimal(0), Decimal(2)) is None


def test_invalid_row_fields_return_field_specific_issues() -> None:
    rows = (
        BlueprintRowInput(
            "自定义题",
            "unknown_widget",
            "automatic",
            0,
            Decimal("0.3"),
            is_custom=True,
            difficulty_percentages=(60, 30, 0),
        ),
        BlueprintRowInput("论述", "long_text", "automatic", 1, Decimal(2)),
    )
    result = validate_blueprint(example_blueprint(rows, target=Decimal("2.3")))
    fields = {issue.field for issue in result.errors}

    assert not result.valid
    assert {"rows[0].control", "rows[0].question_count", "rows[0].points_per_question", "rows[0].difficulty_percentages", "rows[0].question_requirement", "rows[1].scoring_mode"} <= fields


def test_numeric_automatic_scoring_requires_unit_and_tolerance() -> None:
    row = BlueprintRowInput("计算填空", "numeric_text", "automatic", 1, Decimal(2))
    result = validate_blueprint(example_blueprint((row,), target=Decimal(2)))

    assert {issue.field for issue in result.errors} >= {
        "rows[0].numeric_unit",
        "rows[0].numeric_tolerance",
    }


def test_maximum_question_groups_are_enforced() -> None:
    rows = tuple(
        BlueprintRowInput(f"题型 {index}", "single_choice", "automatic", 1, Decimal(1))
        for index in range(11)
    )
    result = validate_blueprint(example_blueprint(rows, target=Decimal(11)))

    assert any(issue.field == "rows" and "10" in issue.message for issue in result.errors)


def test_maximum_total_question_count_is_enforced() -> None:
    rows = (BlueprintRowInput("单选", "single_choice", "automatic", 101, Decimal(1)),)
    result = validate_blueprint(example_blueprint(rows, target=Decimal(101)))

    assert any(issue.field == "total_questions" and "100" in issue.message for issue in result.errors)
