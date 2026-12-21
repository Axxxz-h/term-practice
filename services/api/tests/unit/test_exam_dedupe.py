from types import SimpleNamespace

from app.domain.question import QuestionDraft
from app.services.exam_builder import _dedupe_core, _duplicate_of_recent, _focus_topic_mismatch


def _question(
    text: str,
    *,
    type_name: str = "单项选择",
    control: str = "single_choice",
    answer: object = "",
) -> SimpleNamespace:
    return SimpleNamespace(text=text, type_name=type_name, control=control, answer=answer)


def test_shared_question_template_for_different_topics_is_not_duplicate() -> None:
    previous = _question("根据材料，关于 o 记号（小o）的定义，下列哪项描述是正确的？")
    draft = _question("根据材料，关于θ(g(N))的定义，下列哪项描述是正确的？")

    assert _duplicate_of_recent(draft, [previous]) is False


def test_same_topic_with_shared_template_is_still_duplicate() -> None:
    previous = _question("根据材料，关于Ω(g(N))的定义，下列说法正确的是？")
    draft = _question("根据材料，关于Ω(g(N))的定义，下列哪项描述是正确的？")

    assert _duplicate_of_recent(draft, [previous]) is True


def test_long_identical_sentence_with_different_framing_is_duplicate() -> None:
    previous = _question(
        "程序可以不满足算法的有限性。",
        type_name="判断",
        control="true_false",
    )
    draft = _question(
        "根据课程材料，程序可以不满足算法的有限性（即执行次数有限），该说法是否正确？",
        type_name="判断",
        control="true_false",
    )

    assert _duplicate_of_recent(draft, [previous]) is True


def test_different_questions_about_the_same_topic_are_not_duplicate() -> None:
    previous = _question(
        "根据材料，若 f(N)=O(g(N)) 且 f(N)=Ω(g(N))，则 f(N) 与 g(N) 的关系是？"
    )
    draft = _question("根据材料，关于Ω记号的定义，下列哪项描述是正确的？")

    assert _duplicate_of_recent(draft, [previous]) is False


def test_dedupe_core_strips_shared_exam_boilerplate() -> None:
    assert _dedupe_core("根据材料，关于θ(g(N))的定义，下列哪项描述是正确的？") == "θgn定义"


def test_same_answer_with_similar_stem_is_duplicate() -> None:
    previous = _question(
        "根据材料，程序与算法在性质上的主要区别在于：",
        answer="程序可以不满足算法的有限性",
    )
    draft = _question(
        "根据材料，程序与算法在性质上的区别主要体现在：",
        answer="程序可以不满足算法的有限性",
    )

    assert _duplicate_of_recent(draft, [previous]) is True


def test_same_fact_paraphrased_answer_with_similar_stem_is_duplicate() -> None:
    previous = _question(
        "根据材料，关于算法与程序的说法，正确的是？",
        answer="程序可以不满足算法的有限性",
    )
    draft = _question(
        "根据材料，关于程序与算法的关系，下列说法正确的是？",
        answer="程序可以不满足算法的性质(4)即有限性",
    )

    assert _duplicate_of_recent(draft, [previous]) is True


def test_same_narrow_fact_in_previous_published_exam_is_not_blocked() -> None:
    previous = SimpleNamespace(
        text="根据材料，程序与算法在性质上的主要区别在于：",
        type_name="单项选择",
        control="single_choice",
        answer="程序可以不满足有限性",
        exam_id="previous-exam",
    )
    draft = _question(
        "根据材料，程序与算法在性质上的区别主要体现在：",
        answer="程序可以不满足有限性",
    )

    assert _duplicate_of_recent(draft, [previous]) is False


def test_same_canonical_question_for_same_focus_in_next_exam_is_allowed() -> None:
    text = "请根据材料，写出小o记号（o）的定义。"
    previous = SimpleNamespace(
        text=text,
        type_name="简答",
        control="long_text",
        answer="小o的定义",
        focus_id="focus-o",
        exam_id="previous-exam",
    )
    draft = SimpleNamespace(
        text=text,
        type_name="简答",
        control="long_text",
        answer="小o的定义",
        focus_id="focus-o",
    )

    assert _duplicate_of_recent(draft, [previous]) is True
    assert (
        _duplicate_of_recent(draft, [previous], allow_same_focus_repetition=True) is False
    )


def test_focus_topic_check_blocks_switching_to_another_definition() -> None:
    evidence = SimpleNamespace(id="evidence-1")
    draft = QuestionDraft.from_json(
        {
            "type_name": "单项选择",
            "control": "single_choice",
            "text": "若f(N)=o(g(N))，则说明什么？",
            "points": "2",
            "difficulty": "基础",
            "answer": "f(N)的阶比g(N)低",
            "explanation": "这是小o的定义。",
            "focus_id": "focus-1",
            "evidence_ids": [evidence.id],
            "answer_evidence_ids": [evidence.id],
            "explanation_evidence_ids": [evidence.id],
            "options": ["f(N)的阶比g(N)低", "f(N)的阶比g(N)高", "f(N)与g(N)同阶", "f(N)的阶不低于g(N)"],
            "rubric": [],
        },
        {evidence.id},
    )
    omega_row = {"focus_point": {"title": "Ω的定义：如果存在正的常数C和自然数N0，使得当N≥N0时"}}
    theta_row = {"focus_point": {"title": "θ的定义：定义f(N)= θ(g(N))当且仅当"}}
    generic_row = {"focus_point": {"title": "抽象数据类型是算法的一个数据模型"}}

    assert _focus_topic_mismatch(draft, omega_row) is not None
    assert _focus_topic_mismatch(draft, theta_row) is not None
    assert _focus_topic_mismatch(draft, generic_row) is None

    theta_draft = SimpleNamespace(
        text="根据θ的定义，θ代表什么？",
        explanation="",
        options=[],
        answer="同阶",
    )
    assert _focus_topic_mismatch(theta_draft, theta_row) is None