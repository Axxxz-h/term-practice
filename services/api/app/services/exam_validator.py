import re
from decimal import Decimal, InvalidOperation

from app.domain.blueprint import allocate_difficulty
from app.domain.grading import OBJECTIVE_CONTROLS
from app.domain.question import Exam, Question, QuestionDraft, ValidationError
from app.domain.question_report import EmptyQuestionReportLookup, QuestionReportLookup

DIFFICULTIES = ("基础", "常规", "综合")


class ExamValidator:
    def __init__(self, report_lookup: QuestionReportLookup | None = None) -> None:
        self.report_lookup = report_lookup or EmptyQuestionReportLookup()

    def validate_question(
        self,
        question: Question,
        evidence_by_id: dict,
        allowed_focus_ids: set[str],
        row: dict,
        course_id: str = "",
        expected_difficulty: str | None = None,
    ) -> list[ValidationError]:
        draft = question.draft
        errors: list[ValidationError] = []
        sources = [evidence_by_id.get(source_id) for source_id in draft.evidence_ids]
        if not sources or any(source is None or not source.available for source in sources):
            errors.append(ValidationError("source_missing", "题目缺少有效材料出处", draft.id))
        elif course_id and any(source.course_id != course_id for source in sources):
            errors.append(
                ValidationError("source_out_of_course", "题目来源不属于当前课程", draft.id)
            )

        if not draft.focus_id or draft.focus_id not in allowed_focus_ids:
            errors.append(
                ValidationError("focus_out_of_scope", "题目重点不属于当前课程重点", draft.id)
            )
        if draft.type_name != row.get("type_name") or draft.control != row.get("control"):
            errors.append(
                ValidationError("type_mismatch", "题目题型或作答控件与蓝图不一致", draft.id)
            )
        if draft.points != _decimal(row.get("points_per_question")):
            errors.append(ValidationError("points_mismatch", "题目分值与蓝图不一致", draft.id))
        if draft.difficulty not in DIFFICULTIES:
            errors.append(
                ValidationError("difficulty_invalid", "题目难度不属于蓝图支持的档位", draft.id)
            )
        if expected_difficulty and draft.difficulty != expected_difficulty:
            errors.append(
                ValidationError(
                    "difficulty_slot_mismatch", "题目难度与蓝图分配的题位不一致", draft.id
                )
            )
        if draft.answer is None or draft.answer == "" or draft.answer == [] or draft.answer == {}:
            errors.append(ValidationError("answer_missing", "题目没有可用答案", draft.id))

        if draft.control in {"single_choice", "multi_select"}:
            options_valid = (
                len(draft.options) == 4
                and all(isinstance(item, str) and item.strip() for item in draft.options)
                and len(set(draft.options)) == 4
            )
            if not options_valid:
                errors.append(
                    ValidationError(
                        "options_invalid",
                        "选择题必须提供四个互不相同的非空选项",
                        draft.id,
                    )
                )

        if draft.control in OBJECTIVE_CONTROLS:
            if draft.control == "single_choice" and (
                not isinstance(draft.answer, str)
                or draft.answer not in draft.options
                or len(draft.options) < 2
            ):
                errors.append(
                    ValidationError("answer_invalid", "单选答案必须是唯一有效选项", draft.id)
                )
            if draft.control == "multi_select" and (
                not isinstance(draft.answer, list)
                or not draft.answer
                or any(item not in draft.options for item in draft.answer)
                or len(set(draft.answer)) != len(draft.answer)
            ):
                errors.append(
                    ValidationError("answer_invalid", "多选答案必须是有效且不重复的选项", draft.id)
                )
            if draft.control == "true_false" and not isinstance(draft.answer, bool):
                errors.append(ValidationError("answer_invalid", "判断题答案必须为布尔值", draft.id))

        if row.get("scoring_mode") == "rubric":
            rubric_total = sum((item.points for item in draft.rubric), start=Decimal(0))
            if (
                not draft.rubric
                or any(
                    not item.name.strip() or not item.points.is_finite() or item.points <= 0
                    for item in draft.rubric
                )
                or rubric_total != draft.points
            ):
                errors.append(
                    ValidationError("rubric_sum_mismatch", "量表采分点合计不等于题分", draft.id)
                )
        elif draft.rubric:
            errors.append(
                ValidationError("rubric_unexpected", "自动判分题不应包含主观量表", draft.id)
            )

        if sources and all(source is not None and source.available for source in sources):
            answer_text = _answer_text(draft)
            source_texts = [evidence_by_id[item].text for item in draft.answer_evidence_ids]
            explanation_sources = [
                evidence_by_id[item].text for item in draft.explanation_evidence_ids
            ]
            if draft.control == "true_false" and isinstance(draft.answer, bool):
                answer_supported = True
            elif draft.control == "multi_select" and isinstance(draft.answer, list):
                answer_supported = bool(draft.answer) and all(
                    _supported(item, source_texts) for item in draft.answer
                )
            else:
                answer_supported = bool(answer_text) and _supported(answer_text, source_texts)
            if not answer_supported:
                errors.append(
                    ValidationError(
                        "answer_not_supported", "参考答案无法在所引材料中找到依据", draft.id
                    )
                )
            if not _supported(draft.explanation, explanation_sources):
                errors.append(
                    ValidationError(
                        "explanation_not_supported", "解析无法在所引材料中找到依据", draft.id
                    )
                )
            if not _stem_supported(
                draft.text, [source.text for source in sources if source is not None]
            ):
                errors.append(
                    ValidationError(
                        "question_not_supported", "题干考查内容无法与所引材料建立关联", draft.id
                    )
                )

        fingerprint = question_fingerprint(draft)
        if self.report_lookup.is_blocked(fingerprint, course_id):
            errors.append(
                ValidationError("reported_question", "题目已被举报，不能进入新卷", draft.id)
            )
        return errors

    def validate(
        self,
        exam: Exam,
        evidence_by_id: dict | None = None,
        focus_ids: set[str] | None = None,
    ) -> list[ValidationError]:
        evidence_by_id = evidence_by_id or {}
        focus_ids = focus_ids or set()
        rows = exam.blueprint_payload.get("rows", [])
        errors: list[ValidationError] = []
        expected_count = sum(int(row.get("question_count", 0)) for row in rows)
        if len(exam.questions) != expected_count:
            errors.append(ValidationError("question_count_mismatch", "题数与蓝图不一致"))
        expected_total = sum(
            (
                _decimal(row.get("question_count", 0)) * _decimal(row.get("points_per_question"))
                for row in rows
            ),
            start=Decimal(0),
        )
        if exam.total_score != expected_total:
            errors.append(ValidationError("total_score_mismatch", "总分与蓝图不一致"))

        by_type: dict[str, list[Question]] = {}
        for item in exam.questions:
            by_type.setdefault(item.draft.type_name, []).append(item)
        expected_types = {row.get("type_name") for row in rows}
        if set(by_type) - expected_types:
            errors.append(ValidationError("unexpected_question_type", "试卷含有蓝图之外的题型"))
        for row in rows:
            items = by_type.get(row.get("type_name"), [])
            if len(items) != int(row.get("question_count", 0)):
                errors.append(
                    ValidationError(
                        "type_count_mismatch", f"题型 {row.get('type_name')} 的题数与蓝图不一致"
                    )
                )
            percentages = tuple(row.get("difficulty_percentages", [60, 30, 10]))
            expected_difficulties = allocate_difficulty(
                int(row.get("question_count", 0)), percentages
            )
            actual_difficulties = tuple(
                sum(item.draft.difficulty == name for item in items) for name in DIFFICULTIES
            )
            if actual_difficulties != expected_difficulties:
                errors.append(
                    ValidationError(
                        "difficulty_mismatch", f"题型 {row.get('type_name')} 的难度分配与蓝图不一致"
                    )
                )
            slot_difficulties = [
                name
                for name, count in zip(DIFFICULTIES, expected_difficulties)
                for _ in range(count)
            ]
            for item, expected_difficulty in zip(items, slot_difficulties, strict=False):
                errors.extend(
                    self.validate_question(
                        item,
                        evidence_by_id,
                        focus_ids,
                        row,
                        exam.course_id,
                        expected_difficulty,
                    )
                )
        return errors


def question_fingerprint(draft: QuestionDraft) -> str:
    import hashlib

    canonical = "|".join(
        (
            draft.type_name.casefold(),
            draft.control,
            _compact(draft.text),
            _compact(draft.answer if isinstance(draft.answer, str) else repr(draft.answer)),
            draft.focus_id or "",
        )
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _answer_text(draft: QuestionDraft) -> str:
    if draft.control in {"single_choice", "multi_select"}:
        selected = draft.answer if isinstance(draft.answer, list) else [draft.answer]
        return " ".join(item for item in selected if isinstance(item, str))
    if isinstance(draft.answer, str):
        return draft.answer
    if isinstance(draft.answer, dict):
        return " ".join(str(item) for item in draft.answer.values())
    return ""


def _supported(claim: str, sources: list[str]) -> bool:
    normalized = _compact(claim)
    if len(normalized) < 2:
        return False
    return any(normalized in _compact(source) for source in sources)


def _stem_supported(claim: str, sources: list[str]) -> bool:
    normalized = _compact(claim)
    if len(normalized) < 4:
        return False
    claim_bigrams = {normalized[index : index + 2] for index in range(len(normalized) - 1)}
    for source in sources:
        normalized_source = _compact(source)
        source_bigrams = {
            normalized_source[index : index + 2] for index in range(len(normalized_source) - 1)
        }
        if claim_bigrams and len(claim_bigrams & source_bigrams) / len(claim_bigrams) >= 0.2:
            return True
    return False


def _compact(value: str) -> str:
    return re.sub(r"[^\w]+", "", value.casefold(), flags=re.UNICODE)


def _decimal(value: object) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal("NaN")
