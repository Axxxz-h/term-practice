from dataclasses import replace
from decimal import Decimal
from uuid import uuid4

import pytest

from app.domain.question import EvidenceChunk, Exam, Question, QuestionDraft
from app.services.exam_validator import ExamValidator
from app.services.model_provider import FakeModelProvider, ModelProviderError


def source(text: str = "矩阵乘法满足结合律。") -> EvidenceChunk:
    return EvidenceChunk(str(uuid4()), "course-1", "material-1", 1, "第1章", {"page": 1}, text)


def blueprint_row(**overrides):
    value = {
        "type_name": "简答题",
        "control": "long_text",
        "scoring_mode": "rubric",
        "question_count": 1,
        "points_per_question": "2",
        "difficulty_percentages": [100, 0, 0],
    }
    return {**value, **overrides}


def valid_draft(evidence: EvidenceChunk, **overrides) -> QuestionDraft:
    value = {
        "type_name": "简答题",
        "control": "long_text",
        "text": "说明矩阵乘法的运算性质。",
        "points": "2",
        "difficulty": "基础",
        "answer": "矩阵乘法满足结合律。",
        "explanation": "矩阵乘法满足结合律。",
        "focus_id": "focus-1",
        "evidence_ids": [evidence.id],
        "rubric": [{"name": "说明结合律", "points": "2"}],
    }
    return QuestionDraft.from_json({**value, **overrides}, {evidence.id})


def make_exam(question: Question, row=None) -> Exam:
    current = row or blueprint_row()
    return Exam(
        course_id="course-1",
        blueprint_version_id="blueprint-1",
        focus_version_id="focus-version-1",
        blueprint_payload={
            "target_score": "2",
            "rows": [current],
        },
        questions=[question],
    )


def test_question_draft_parses_json_and_rejects_unknown_or_missing_evidence() -> None:
    evidence = source()
    draft = valid_draft(evidence)
    assert draft.points == Decimal(2)
    assert draft.evidence_ids == (evidence.id,)

    with pytest.raises(ValueError, match="未支持字段"):
        QuestionDraft.from_json({"unexpected": True})
    with pytest.raises(ValueError, match="未提供的证据"):
        QuestionDraft.from_json(
            {
                "type_name": "简答题",
                "control": "long_text",
                "text": "题目",
                "points": 2,
                "difficulty": "基础",
                "answer": "答案",
                "explanation": "解析",
                "evidence_ids": [str(uuid4())],
            },
            {evidence.id},
        )


def test_fake_model_provider_parses_json_rejects_invalid_content_and_surfaces_timeout() -> None:
    evidence = source()
    row = blueprint_row()
    provider = FakeModelProvider()
    draft = provider.generate_json({"type": "object"}, [evidence], row)
    assert draft.evidence_ids == (evidence.id,)
    assert len(provider.calls) == 1
    assert provider.calls[0][0] == {"type": "object"}
    assert provider.calls[0][1] == [evidence]

    invalid = FakeModelProvider(responses=["not json"])
    with pytest.raises(ModelProviderError, match="模型响应无效"):
        invalid.generate_json({}, [evidence], row)
    with pytest.raises(ModelProviderError, match="超时"):
        FakeModelProvider(timeout=True).generate_json({}, [evidence], row)


def test_choice_questions_require_exactly_four_distinct_non_empty_options() -> None:
    evidence = source("矩阵乘法满足结合律。")
    row = blueprint_row(
        type_name="单项选择",
        control="single_choice",
        scoring_mode="automatic",
        rubric_criteria=[],
    )
    valid = QuestionDraft.from_json(
        {
            "type_name": "单项选择",
            "control": "single_choice",
            "text": "矩阵乘法满足什么性质？",
            "points": "2",
            "difficulty": "基础",
            "answer": "结合律",
            "explanation": "矩阵乘法满足结合律。",
            "focus_id": "focus-1",
            "evidence_ids": [evidence.id],
            "answer_evidence_ids": [evidence.id],
            "explanation_evidence_ids": [evidence.id],
            "options": ["结合律", "分配律", "交换律", "消去律"],
            "rubric": [],
        },
        {evidence.id},
    )
    validator = ExamValidator()
    assert validator.validate_question(
        Question(valid, number=1), {evidence.id: evidence}, {"focus-1"}, row, "course-1", "基础"
    ) == []

    for options in (
        ["结合律", "分配律", "交换律"],
        ["结合律", "分配律", "交换律", "交换律"],
        ["结合律", "分配律", "", ""],
        ["结合律", "分配律", "交换律", "消去律", "多余项"],
    ):
        draft = replace(valid, options=tuple(options))
        errors = validator.validate_question(
            Question(draft, number=1), {evidence.id: evidence}, {"focus-1"}, row, "course-1", "基础"
        )
        assert "options_invalid" in {error.code for error in errors}


def test_single_question_rejects_missing_or_foreign_source_and_bad_rubric() -> None:
    evidence = source()
    validator = ExamValidator()
    missing = Question(replace(valid_draft(evidence), evidence_ids=()))
    foreign = Question(replace(valid_draft(evidence), evidence_ids=(str(uuid4()),)))
    bad_rubric = Question(valid_draft(evidence, rubric=[{"name": "采分点", "points": "1"}]))

    assert "source_missing" in {
        error.code for error in validator.validate(make_exam(missing), {}, {"focus-1"})
    }
    assert "source_missing" in {
        error.code
        for error in validator.validate(make_exam(foreign), {evidence.id: evidence}, {"focus-1"})
    }
    assert "rubric_sum_mismatch" in {
        error.code
        for error in validator.validate(make_exam(bad_rubric), {evidence.id: evidence}, {"focus-1"})
    }


def test_single_question_rejects_answer_not_supported_by_its_evidence() -> None:
    evidence = source("矩阵乘法满足结合律。")
    draft = valid_draft(
        evidence, answer="矩阵乘法满足交换律。", explanation="材料明确说明矩阵乘法满足交换律。"
    )
    errors = ExamValidator().validate(
        make_exam(Question(draft)), {evidence.id: evidence}, {"focus-1"}
    )
    assert "answer_not_supported" in {error.code for error in errors}


def test_multi_select_checks_each_selected_option_individually_against_evidence() -> None:
    evidence = source(
        "创建虚拟环境：conda create -n rag_system python=3.10。"
        "核心价值：实现项目依赖的完全隔离。"
    )
    row = blueprint_row(
        type_name="多项选择",
        control="multi_select",
        scoring_mode="automatic",
        rubric_criteria=[],
    )
    payload = {
        "type_name": "多项选择",
        "control": "multi_select",
        "text": "关于创建虚拟环境，下列说法正确的有哪些？",
        "points": "2",
        "difficulty": "基础",
        "answer": ["conda create -n rag_system python=3.10", "实现项目依赖的完全隔离"],
        "explanation": "创建虚拟环境：conda create -n rag_system python=3.10。",
        "focus_id": "focus-1",
        "evidence_ids": [evidence.id],
        "answer_evidence_ids": [evidence.id],
        "explanation_evidence_ids": [evidence.id],
        "options": [
            "conda create -n rag_system python=3.10",
            "实现项目依赖的完全隔离",
            "pip install rag_system",
            "全局安装所有依赖",
        ],
        "rubric": [],
    }
    draft = QuestionDraft.from_json(payload, {evidence.id})
    validator = ExamValidator()
    args = ({evidence.id: evidence}, {"focus-1"}, row, "course-1", "基础")
    assert validator.validate_question(Question(draft, number=1), *args) == []

    bad = replace(draft, answer=["conda create -n rag_system python=3.10", "全局安装所有依赖"])
    errors = validator.validate_question(Question(bad, number=1), *args)
    assert "answer_not_supported" in {error.code for error in errors}


def test_true_false_boolean_answer_does_not_require_substring_grounding() -> None:
    evidence = source("矩阵乘法满足结合律。")
    row = blueprint_row(
        type_name="判断",
        control="true_false",
        scoring_mode="automatic",
        rubric_criteria=[],
    )
    draft = QuestionDraft.from_json(
        {
            "type_name": "判断",
            "control": "true_false",
            "text": "矩阵乘法满足结合律吗？",
            "points": "2",
            "difficulty": "基础",
            "answer": True,
            "explanation": "矩阵乘法满足结合律。",
            "focus_id": "focus-1",
            "evidence_ids": [evidence.id],
            "answer_evidence_ids": [evidence.id],
            "explanation_evidence_ids": [evidence.id],
            "options": [],
            "rubric": [],
        },
        {evidence.id},
    )
    errors = ExamValidator().validate_question(
        Question(draft, number=1), {evidence.id: evidence}, {"focus-1"}, row, "course-1", "基础"
    )
    assert errors == []


def test_single_question_rejects_question_stem_without_material_support() -> None:
    evidence = source("矩阵乘法满足结合律。")
    draft = valid_draft(evidence, text="介绍现代机器学习模型的训练方法。")
    errors = ExamValidator().validate(
        make_exam(Question(draft)), {evidence.id: evidence}, {"focus-1"}
    )
    assert "question_not_supported" in {error.code for error in errors}


def test_question_report_lookup_receives_real_course_id_and_blocks_question() -> None:
    evidence = source()
    calls = []

    class Lookup:
        def is_blocked(self, question_fingerprint: str, course_id: str) -> bool:
            calls.append((question_fingerprint, course_id))
            return True

    errors = ExamValidator(Lookup()).validate(
        make_exam(Question(valid_draft(evidence))), {evidence.id: evidence}, {"focus-1"}
    )
    assert "reported_question" in {error.code for error in errors}
    assert calls[0][1] == "course-1"


def test_full_validator_checks_question_total_type_count_and_allocated_difficulty() -> None:
    evidence = source()
    row = blueprint_row(
        question_count=2, points_per_question="1", difficulty_percentages=[50, 50, 0]
    )
    first = Question(valid_draft(evidence, points="1", difficulty="基础"), number=1)
    wrong = Question(
        valid_draft(evidence, points="1", type_name="选择题", difficulty="基础"), number=2
    )
    exam = Exam(
        "course-1",
        "blueprint-1",
        "focus-version-1",
        {"target_score": "2", "rows": [row]},
        [first, wrong],
    )

    errors = ExamValidator().validate(exam, {evidence.id: evidence}, {"focus-1"})
    codes = {error.code for error in errors}
    assert "type_count_mismatch" in codes
    assert "difficulty_mismatch" in codes


def test_full_validator_rejects_total_score_and_question_count_mismatch() -> None:
    evidence = source()
    exam = make_exam(Question(valid_draft(evidence, points="1")), blueprint_row(question_count=2))
    codes = {
        error.code for error in ExamValidator().validate(exam, {evidence.id: evidence}, {"focus-1"})
    }
    assert {"total_score_mismatch", "question_count_mismatch"} <= codes


def test_difficulty_allocator_distributes_exact_integer_counts() -> None:
    evidence = source()
    row = blueprint_row(
        question_count=3, points_per_question="1", difficulty_percentages=[60, 30, 10]
    )
    questions = [
        Question(valid_draft(evidence, points="1", difficulty=difficulty), number=index + 1)
        for index, difficulty in enumerate(("基础", "基础", "常规"))
    ]
    exam = Exam(
        "course-1",
        "blueprint-1",
        "focus-version-1",
        {"rows": [row], "target_score": "3"},
        questions,
    )
    errors = ExamValidator().validate(exam, {evidence.id: evidence}, {"focus-1"})
    assert "difficulty_mismatch" not in {error.code for error in errors}
