from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from time import time
from uuid import uuid4

from sqlalchemy import JSON, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.domain.grading import (
    AVAILABLE_CONTROLS,
    AVAILABLE_SCORING_MODES,
    OBJECTIVE_CONTROLS,
    BlueprintControl,
    ScoringMode,
)

MAX_BLUEPRINT_ROWS = 10
MAX_BLUEPRINT_QUESTIONS = 100
DEFAULT_DIFFICULTY = (60, 30, 10)
DIFFICULTY_NAMES = ("基础", "常规", "综合")


@dataclass(frozen=True)
class RubricCriterionInput:
    name: str
    points: Decimal


@dataclass(frozen=True)
class BlueprintRowInput:
    type_name: str
    control: str
    scoring_mode: str
    question_count: int
    points_per_question: Decimal
    difficulty_percentages: tuple[int, int, int] = DEFAULT_DIFFICULTY
    is_custom: bool = False
    question_requirement: str = ""
    sample_format: str = ""
    rubric_criteria: tuple[RubricCriterionInput, ...] = ()
    numeric_unit: str | None = None
    numeric_tolerance: Decimal | None = None


@dataclass(frozen=True)
class BlueprintInput:
    target_score: Decimal
    duration_minutes: int
    rows: tuple[BlueprintRowInput, ...]
    exam_scope: str = ""
    timer_enabled: bool = False


@dataclass(frozen=True)
class BlueprintIssue:
    field: str
    message: str
    row_index: int | None = None


@dataclass(frozen=True)
class BlueprintRowResult:
    row_index: int
    row_score: Decimal
    score_share_percent: Decimal
    difficulty_counts: tuple[int, int, int]


@dataclass(frozen=True)
class BlueprintValidation:
    valid: bool
    target_score: Decimal
    calculated_total: Decimal
    difference: Decimal
    total_questions: int
    rows: tuple[BlueprintRowResult, ...]
    paper_difficulty_counts: tuple[int, int, int]
    errors: tuple[BlueprintIssue, ...]


class BlueprintVersion(Base):
    __tablename__ = "blueprint_versions"
    __table_args__ = (
        UniqueConstraint("course_id", "version", name="uq_blueprint_course_version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24), index=True)
    payload: Mapped[dict] = mapped_column(JSON)
    validation: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[int] = mapped_column(Integer, default=lambda: int(time()))


def calculate_exam_score(rows: tuple[BlueprintRowInput, ...] | list[BlueprintRowInput]) -> Decimal:
    return sum(
        (Decimal(row.question_count) * row.points_per_question for row in rows),
        start=Decimal(0),
    )


def allocate_difficulty(
    question_count: int,
    percentages: tuple[int, int, int],
) -> tuple[int, int, int]:
    if isinstance(question_count, bool) or not isinstance(question_count, int) or question_count < 0:
        raise ValueError("Question count must be a nonnegative integer")
    if not _valid_percentages(percentages):
        raise ValueError("Difficulty percentages must be three integers from 0 to 100 summing to 100")

    products = [question_count * percentage for percentage in percentages]
    counts = [product // 100 for product in products]
    remainders = [product % 100 for product in products]
    remaining = question_count - sum(counts)
    order = sorted(range(3), key=lambda index: (-remainders[index], index))
    for index in order[:remaining]:
        counts[index] += 1
    return tuple(counts)


def _valid_percentages(percentages: object) -> bool:
    if not isinstance(percentages, (tuple, list)) or len(percentages) != 3:
        return False
    if any(
        isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > 100
        for value in percentages
    ):
        return False
    return sum(percentages) == 100


def _valid_half_point(value: Decimal) -> bool:
    return value.is_finite() and value > 0 and (value * 2) == (value * 2).to_integral_value()


def _decimal(value: Decimal | int | str) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal("NaN")


def validate_blueprint(data: BlueprintInput) -> BlueprintValidation:
    errors: list[BlueprintIssue] = []
    target_score = _decimal(data.target_score)
    if not _valid_half_point(target_score):
        errors.append(BlueprintIssue("target_score", "目标总分必须大于 0，并以 0.5 分为最小单位。"))
    if (
        isinstance(data.duration_minutes, bool)
        or not isinstance(data.duration_minutes, int)
        or data.duration_minutes <= 0
    ):
        errors.append(BlueprintIssue("duration_minutes", "考试时长必须是正整数。"))
    input_rows = data.rows if isinstance(data.rows, (tuple, list)) else ()
    if not input_rows:
        errors.append(BlueprintIssue("rows", "至少设置一种题型。"))
    if len(input_rows) > MAX_BLUEPRINT_ROWS:
        errors.append(BlueprintIssue("rows", f"每卷最多设置 {MAX_BLUEPRINT_ROWS} 个题型分组。"))

    total_questions = 0
    calculated_total = Decimal(0)
    row_scores: list[Decimal] = []
    row_difficulty_counts: list[tuple[int, int, int]] = []
    paper_difficulty = [0, 0, 0]

    for index, row in enumerate(input_rows):
        prefix = f"rows[{index}]"
        row_name = row.type_name.strip() if isinstance(row.type_name, str) else ""
        if not row_name:
            errors.append(BlueprintIssue(f"{prefix}.type_name", "题型名称不能为空。", index))

        if (
            isinstance(row.question_count, bool)
            or not isinstance(row.question_count, int)
            or row.question_count <= 0
        ):
            errors.append(BlueprintIssue(f"{prefix}.question_count", "题数必须是正整数。", index))
            question_count = 0
        else:
            question_count = row.question_count
            total_questions += question_count

        points = _decimal(row.points_per_question)
        if not _valid_half_point(points):
            errors.append(
                BlueprintIssue(
                    f"{prefix}.points_per_question",
                    "单题分值必须大于 0，并以 0.5 分为最小配置单位。",
                    index,
                )
            )
            points = Decimal(0)
        row_score = Decimal(question_count) * points
        calculated_total += row_score
        row_scores.append(row_score)

        control = row.control.strip() if isinstance(row.control, str) else ""
        if control not in AVAILABLE_CONTROLS:
            errors.append(BlueprintIssue(f"{prefix}.control", "请选择首版支持的作答控件。", index))
        mode = row.scoring_mode.strip() if isinstance(row.scoring_mode, str) else ""
        if mode not in AVAILABLE_SCORING_MODES:
            errors.append(BlueprintIssue(f"{prefix}.scoring_mode", "请选择评分方式。", index))
        requirement = row.question_requirement if isinstance(row.question_requirement, str) else ""
        if row.is_custom and not requirement.strip():
            errors.append(
                BlueprintIssue(f"{prefix}.question_requirement", "自定义题型必须填写题面要求。", index)
            )
        if control in OBJECTIVE_CONTROLS and mode != ScoringMode.AUTOMATIC.value:
            errors.append(
                BlueprintIssue(f"{prefix}.scoring_mode", "单选、多选和判断使用自动判分。", index)
            )
        if control == BlueprintControl.LONG_TEXT.value and mode != ScoringMode.RUBRIC.value:
            errors.append(BlueprintIssue(f"{prefix}.scoring_mode", "长文本题必须使用评分量表。", index))

        if mode == ScoringMode.RUBRIC.value:
            criteria = row.rubric_criteria if isinstance(row.rubric_criteria, (tuple, list)) else ()
            if not criteria:
                errors.append(BlueprintIssue(f"{prefix}.rubric_criteria", "量表评分需至少设置一个采分点。", index))
            else:
                criterion_total = Decimal(0)
                for criterion_index, criterion in enumerate(criteria):
                    criterion_name = criterion.name if isinstance(criterion.name, str) else ""
                    if not criterion_name.strip():
                        errors.append(
                            BlueprintIssue(
                                f"{prefix}.rubric_criteria[{criterion_index}].name",
                                "采分点名称不能为空。",
                                index,
                            )
                        )
                    criterion_points = _decimal(criterion.points)
                    if not _valid_half_point(criterion_points):
                        errors.append(
                            BlueprintIssue(
                                f"{prefix}.rubric_criteria[{criterion_index}].points",
                                "采分点分值必须大于 0，且以 0.5 分为单位。",
                                index,
                            )
                        )
                    else:
                        criterion_total += criterion_points
                if points > 0 and criterion_total != points:
                    errors.append(
                        BlueprintIssue(
                            f"{prefix}.rubric_criteria",
                            f"每题量表采分点合计为 {criterion_total} 分，应等于单题分值 {points} 分。",
                            index,
                        )
                    )

        if control == BlueprintControl.NUMERIC_TEXT.value and mode == ScoringMode.AUTOMATIC.value:
            if not (row.numeric_unit or "").strip():
                errors.append(BlueprintIssue(f"{prefix}.numeric_unit", "自动判分的数值题需声明单位。", index))
            tolerance = _decimal(row.numeric_tolerance) if row.numeric_tolerance is not None else Decimal("NaN")
            if not tolerance.is_finite() or tolerance < 0:
                errors.append(
                    BlueprintIssue(f"{prefix}.numeric_tolerance", "自动判分的数值题需声明非负容差。", index)
                )

        percentages = row.difficulty_percentages
        if not _valid_percentages(percentages):
            errors.append(
                BlueprintIssue(
                    f"{prefix}.difficulty_percentages",
                    "基础、常规、综合比例须为 0 到 100 的整数且合计 100%。",
                    index,
                )
            )
            allocation = (0, 0, 0)
        else:
            allocation = allocate_difficulty(question_count, percentages)
        for difficulty_index, count in enumerate(allocation):
            paper_difficulty[difficulty_index] += count
        row_difficulty_counts.append(allocation)

    if total_questions > MAX_BLUEPRINT_QUESTIONS:
        errors.append(
            BlueprintIssue(
                "total_questions",
                f"每卷最多 {MAX_BLUEPRINT_QUESTIONS} 道题；请拆分为多卷，不会自动裁剪。",
            )
        )

    difference = target_score - calculated_total if target_score.is_finite() else Decimal(0)
    if target_score.is_finite() and calculated_total != target_score:
        errors.append(
            BlueprintIssue(
                "target_score",
                f"当前题目合计 {calculated_total} 分，目标总分 {target_score} 分，差额 {difference} 分。",
            )
        )

    row_results = tuple(
        BlueprintRowResult(
            row_index=index,
            row_score=row_score,
            score_share_percent=(row_score * 100 / calculated_total).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if calculated_total > 0
            else Decimal(0),
            difficulty_counts=row_difficulty_counts[index],
        )
        for index, row_score in enumerate(row_scores)
    )

    return BlueprintValidation(
        valid=not errors,
        target_score=target_score,
        calculated_total=calculated_total,
        difference=difference,
        total_questions=total_questions,
        rows=row_results,
        paper_difficulty_counts=tuple(paper_difficulty),
        errors=tuple(errors),
    )
