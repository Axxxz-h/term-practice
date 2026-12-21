from dataclasses import replace
from decimal import Decimal
from uuid import uuid4

import pytest

from app.domain.question import EvidenceChunk, Exam, Question, QuestionDraft
from app.services.exam_builder import _grounded_explanation_fallback
from app.services.exam_validator import ExamValidator, _grounded_claim_supported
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


def test_subjective_question_rejects_unexpected_options() -> None:
    evidence = source()
    draft = valid_draft(
        evidence,
        options=["结论正确", "过程完整", "依据充分", "无干扰项"],
    )
    errors = ExamValidator().validate_question(
        Question(draft, number=1),
        {evidence.id: evidence},
        {"focus-1"},
        blueprint_row(),
        "course-1",
        "基础",
    )

    assert "options_unexpected" in {error.code for error in errors}


def test_choice_question_rejects_unselected_option_quoted_verbatim_from_source() -> None:
    evidence = source("运算规则：O(f)+O(g)=O(max(f,g))；O(f)O(g)=O(fg)；O(f)+O(g)=O(f+g)。")
    row = blueprint_row(
        type_name="多项选择",
        control="multi_select",
        scoring_mode="automatic",
        rubric_criteria=[],
    )
    draft = QuestionDraft.from_json(
        {
            "type_name": "多项选择",
            "control": "multi_select",
            "text": "根据材料，关于O的运算规则，下列正确的有？",
            "points": "2",
            "difficulty": "基础",
            "answer": ["O(f)O(g)=O(fg)", "O(f)+O(g)=O(f+g)"],
            "explanation": "O(f)O(g)=O(fg)；O(f)+O(g)=O(f+g)。",
            "focus_id": "focus-1",
            "evidence_ids": [evidence.id],
            "answer_evidence_ids": [evidence.id],
            "explanation_evidence_ids": [evidence.id],
            "options": [
                "O(f)+O(g)=O(max(f,g))",
                "O(f)O(g)=O(fg)",
                "O(f)+O(g)=O(f+g)",
                "O(f)+O(g)=O(f*g)",
            ],
            "rubric": [],
        },
        {evidence.id},
    )
    errors = ExamValidator().validate_question(
        Question(draft, number=1),
        {evidence.id: evidence},
        {"focus-1"},
        row,
        "course-1",
        "基础",
    )

    assert "ambiguous_options" in {error.code for error in errors}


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


def test_explanation_accepts_faithful_summary_of_cited_material() -> None:
    evidence = source(
        "*\n学习要点: \n\uf0b7 理解算法的概念。\n"
        "\uf0b7 理解什么是程序，程序与算法的区别和内在联系。\n"
        "\uf0b7 掌握算法的计算复杂性概念。\n"
        "\uf0b7 掌握算法渐近复杂性的数学表述。\n"
        "\uf0b7 掌握用C++语言描述算法的方法。"
    )
    row = blueprint_row(
        type_name="简答",
        control="long_text",
        scoring_mode="rubric",
        points_per_question="2",
    )
    validator = ExamValidator()
    args = ({evidence.id: evidence}, {"focus-1"}, row, "course-1", "基础")
    base = valid_draft(
        evidence,
        type_name="简答",
        control="long_text",
        text="根据课程材料，下列关于算法与程序的说法正确的是？",
        answer="掌握用C++语言描述算法的方法。",
        rubric=[{"name": "学习要点", "points": "2"}],
    )

    for explanation in (
        (
            "材料中明确列出的学习要点包括：理解算法的概念、理解程序与算法的区别和内在联系、"
            "掌握算法的计算复杂性概念、掌握算法渐近复杂性的数学表述以及掌握用C++语言描述算法的方法。"
        ),
        (
            "材料中列出的学习要点包括：理解算法的概念；理解什么是程序，程序与算法的区别和内在联系；"
            "掌握算法的计算复杂性概念；掌握算法渐近复杂性的数学表述；"
            "掌握用C++语言描述算法的方法。因此，掌握用C++语言描述算法的方法是明确列出的学习要点之一。"
        ),
        "学习要点中明确列出了掌握用C++语言描述算法的方法。",
    ):
        draft = replace(base, explanation=explanation)
        assert validator.validate_question(Question(draft, number=1), *args) == []


def test_explanation_accepts_numbered_evidence_quotes_with_brief_intro() -> None:
    evidence = source(
        "根据O的定义，容易证明它有如下运算规则：\n"
        "(1)O(f)+O(g)=O(max(f,g))；\n(2)O(f)+O(g)=O(f+g)；\n"
        "(3)O(f)O(g)=O(fg)；\n(4)如果g(N)=O(f(N))，则O(f)+O(g)=O(f)；\n"
        "(5)O(Cf(N))=O(f(N))，其中C是一个正的常数；\n(6)f=O(f)。"
    )
    draft = valid_draft(
        evidence,
        text="根据材料，列举O的运算规则。",
        answer="O(Cf(N))=O(f(N))",
        explanation=(
            "材料列出了O的运算规则，其中第(5)条指出“O(Cf(N))=O(f(N))，其中C是一个正的常数”；"
            "第(4)条指出“如果g(N)=O(f(N))，则O(f)+O(g)=O(f)”；第(6)条指出“f=O(f)”。"
        ),
    )
    args = ({evidence.id: evidence}, {"focus-1"}, blueprint_row(), "course-1", "基础")
    assert ExamValidator().validate_question(Question(draft, number=1), *args) == []


def test_explanation_accepts_quoted_original_sentences_with_source_intro() -> None:
    evidence = source(
        "算法复杂性是算法运行所需要的计算机资源的量，需要时间资源的量称为时间复杂性，"
        "需要的空间资源的量称为空间复杂性。一般把时间复杂性和空间复杂性分开，"
        "并分别用T和S来表示。"
    )
    draft = valid_draft(
        evidence,
        text="根据材料，说明算法复杂性、时间复杂性和空间复杂性的含义。",
        answer="需要时间资源的量称为时间复杂性，需要的空间资源的量称为空间复杂性。",
        explanation=(
            "材料原句指出：‘算法复杂性是算法运行所需要的计算机资源的量，"
            "需要时间资源的量称为时间复杂性，需要的空间资源的量称为空间复杂性’，"
            "以及‘一般把时间复杂性和空间复杂性分开，并分别用T和S来表示’。"
        ),
    )
    args = ({evidence.id: evidence}, {"focus-1"}, blueprint_row(), "course-1", "基础")
    assert ExamValidator().validate_question(Question(draft, number=1), *args) == []


def test_loose_explanation_falls_back_to_verbatim_cited_sentence() -> None:
    evidence = source(
        "• 有限性：算法中每条指令的执行次数有限，执行每条指令的时间也有限。\n"
        "• 确定性：组成算法的每条指令清晰、无歧义。"
    )
    draft = valid_draft(
        evidence,
        text="根据材料，算法的有限性是指什么？",
        answer="算法中每条指令的执行次数有限，执行每条指令的时间也有限。",
        explanation="材料明确说明算法满足有限性，这是算法必须具备的性质。",
    )
    args = ({evidence.id: evidence}, {"focus-1"}, blueprint_row(), "course-1", "基础")
    assert "explanation_not_supported" in {
        error.code for error in ExamValidator().validate_question(Question(draft, number=1), *args)
    }
    fallback = _grounded_explanation_fallback(draft, {evidence.id: evidence})
    assert fallback is not None
    assert "执行每条指令的时间也有限" in fallback
    repaired = replace(draft, explanation=fallback)
    assert ExamValidator().validate_question(Question(repaired, number=1), *args) == []


def test_grounded_explanation_fallback_keeps_wrapped_source_sentence_whole() -> None:
    evidence = source(
        "算法复杂性是算法运行所需要的计算机资源的量，\n"
        "需要时间资源的量称为时间复杂性，需要的空间资源的\n"
        "量称为空间复杂性。一般把时间复杂性和空间复杂性分开，并分别用T和S来\n"
        "表示。"
    )
    draft = valid_draft(
        evidence,
        text="根据材料，说明时间复杂性和空间复杂性的含义。",
        answer="需要时间资源的量称为时间复杂性，需要的空间资源的量称为空间复杂性。",
        explanation="材料说明时间复杂性和空间复杂性分别是时间资源和空间资源的量，这句话是概括。",
    )
    fallback = _grounded_explanation_fallback(draft, {evidence.id: evidence})
    assert fallback is not None
    assert "需要的空间资源的量称为空间复杂性。" in fallback
    assert "计算机资源的量，需要时间资源的量" in fallback


def test_explanation_rejects_changed_polarity_or_invented_constraints() -> None:
    evidence = source("矩阵乘法满足结合律。")
    validator = ExamValidator()
    row = blueprint_row()
    args = ({evidence.id: evidence}, {"focus-1"}, row, "course-1", "基础")
    base = valid_draft(evidence)

    for explanation in (
        "矩阵乘法不满足结合律。",
        "矩阵乘法满足结合律，并且总是可以交换。",
        "材料说明矩阵乘法只能按顺序相乘。",
    ):
        draft = replace(base, explanation=explanation)
        errors = validator.validate_question(Question(draft, number=1), *args)
        assert "explanation_not_supported" in {error.code for error in errors}


def test_generic_material_reference_stem_is_accepted_but_unrelated_topic_is_not() -> None:
    evidence = source("矩阵乘法满足结合律。")
    validator = ExamValidator()
    row = blueprint_row()
    args = ({evidence.id: evidence}, {"focus-1"}, row, "course-1", "基础")
    base = valid_draft(evidence)

    generic_stem = replace(base, text="根据提供的课程学习要点，下列哪些内容属于本章要求掌握的范围？")
    assert validator.validate_question(Question(generic_stem, number=1), *args) == []

    unrelated_stem = replace(base, text="根据课程材料，介绍量子力学的基本原理和实验方法。")
    errors = validator.validate_question(Question(unrelated_stem, number=1), *args)
    assert "question_not_supported" in {error.code for error in errors}


def test_subjective_answer_accepts_faithful_summary_but_rejects_invented_claim() -> None:
    evidence = source("算法具有有穷性、确定性、可行性和输入输出五个特征。")
    validator = ExamValidator()
    row = blueprint_row()
    args = ({evidence.id: evidence}, {"focus-1"}, row, "course-1", "基础")
    base = valid_draft(evidence)

    summarized = replace(
        base,
        text="说明算法的基本特征。",
        answer="算法具有有穷性、确定性、可行性和输入输出特征。",
        explanation="材料指出算法具有有穷性、确定性、可行性和输入输出五个特征。",
    )
    assert validator.validate_question(Question(summarized, number=1), *args) == []

    invented = replace(
        base,
        text="说明算法的基本特征。",
        answer="算法必须用递归实现，且时间复杂度为O(n)。",
        explanation="算法必须用递归实现。",
    )
    assert "answer_not_supported" in {
        error.code for error in validator.validate_question(Question(invented, number=1), *args)
    }


def test_subjective_answer_ignores_rubric_labels_and_condition_framing() -> None:
    text = (
        "Ω的定义：如果存在正的常数C和自然数N0，使得当N≥N0时有f(N)≥Cg(N)，"
        "则称函数f(N)当N充分大时下有界，且g(N)是它的一个下界，记为f(N)=Ω(g(N))。"
        "即f(N)的阶不低于g(N)的阶。"
    )
    evidence = source(text)
    base = valid_draft(evidence, text="请说明Ω的定义及其阶关系。")
    validator = ExamValidator()
    args = ({evidence.id: evidence}, {"focus-1"}, blueprint_row(), "course-1", "基础")
    answers = (
        (
            "f(N)=Ω(g(N)) 的数学条件为：如果存在正的常数 C 和自然数 N0，使得当 N ≥ N0 时有 "
            "f(N) ≥ Cg(N)。该定义表明 f(N) 当 N 充分大时下有界，且 g(N) 是它的一个下界，"
            "即 f(N) 的阶不低于 g(N) 的阶。"
        ),
        (
            "结论：f(N) = Ω(g(N))。过程：需要存在正的常数C和自然数N0，使得当N≥N0时，有f(N)≥Cg(N)。"
            "依据：此时称函数f(N)当N充分大时下有界，g(N)是它的一个下界；即f(N)的阶不低于g(N)的阶。"
        ),
    )
    for answer in answers:
        draft = replace(base, answer=answer, explanation=text)
        assert validator.validate_question(Question(draft, number=1), *args) == []


def test_single_choice_accepts_faithful_paraphrase_with_pronoun_resolved() -> None:
    evidence = source(
        "Ω的定义：如果存在正的常数C和自然数N0，使得当N≥N0时有f(N)≥Cg(N)，"
        "则称函数f(N)当N充分大时下有界，且g(N)是它的一个下界，记为f(N)=Ω(g(N))。"
    )
    row = blueprint_row(
        type_name="单项选择",
        control="single_choice",
        scoring_mode="automatic",
        rubric_criteria=[],
    )
    draft = QuestionDraft.from_json(
        {
            "type_name": "单项选择",
            "control": "single_choice",
            "text": "根据材料中关于Ω的定义，若f(N)=Ω(g(N))，下列描述正确的是？",
            "points": "2",
            "difficulty": "基础",
            "answer": "g(N)是f(N)的一个下界",
            "explanation": "g(N)是它的一个下界，记为f(N)=Ω(g(N))。",
            "focus_id": "focus-1",
            "evidence_ids": [evidence.id],
            "answer_evidence_ids": [evidence.id],
            "explanation_evidence_ids": [evidence.id],
            "options": [
                "g(N)是f(N)的一个下界",
                "f(N)的阶比g(N)低",
                "f(N)与g(N)同阶",
                "f(N)的阶比g(N)高",
            ],
            "rubric": [],
        },
        {evidence.id},
    )
    assert ExamValidator().validate_question(
        Question(draft, number=1), {evidence.id: evidence}, {"focus-1"}, row, "course-1", "基础"
    ) == []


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

    all_options = replace(draft, answer=list(draft.options))
    errors = validator.validate_question(Question(all_options, number=1), *args)
    assert "answer_count_invalid" in {error.code for error in errors}

    single_only = replace(draft, answer=[draft.options[0]])
    errors = validator.validate_question(Question(single_only, number=1), *args)
    assert "answer_count_invalid" in {error.code for error in errors}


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


def test_claim_truncating_source_enumeration_is_rejected() -> None:
    source_text = (
        "这个量应该只依赖于算法要解的问题的规模、算法的输入和算法本身的函数。"
    )
    assert _grounded_claim_supported(
        "算法复杂性只依赖于算法要解的问题的规模", [source_text]
    ) is False
