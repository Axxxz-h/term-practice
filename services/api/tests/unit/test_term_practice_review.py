"""回归用例仅使用合成数据，不请求模型。
"""

from dataclasses import replace

from app.domain.focus import EvidenceReference
from app.domain.question import EvidenceChunk, Question
from app.services.exam_validator import ExamValidator, _grounded_claim_supported
from app.services.focus_service import filter_evidence_for_scope, find_scope_gaps
from app.services.model_provider import FakeModelProvider


def _case(control, type_name):
    source = EvidenceChunk(
        "s1", "c1", "m1", 1, "第一章", {"page": 1},
        "矩阵乘法满足结合律。矩阵乘法满足分配律。",
    )
    row = {
        "type_name": type_name,
        "control": control,
        "scoring_mode": "automatic",
        "focus_id": "f1",
        "points_per_question": "2",
        "difficulty": "基础",
    }
    draft = FakeModelProvider().generate_json({}, [source], row)

    def validate(item):
        return ExamValidator().validate_question(
            Question(item, number=1), {source.id: source}, {"f1"}, row, "c1", "基础"
        )

    return draft, validate


def test_demo_multi_select_is_valid():
    draft, validate = _case("multi_select", "多项选择")
    assert not validate(draft)


def test_reject_inverted_true_false_answer():
    draft, validate = _case("true_false", "判断")
    correct = replace(
        draft, text="矩阵乘法满足结合律。", answer=True, explanation="矩阵乘法满足结合律。"
    )
    assert not validate(correct)
    assert validate(replace(correct, answer=False)), "把原文直接肯定的命题标错，应该被拦截"


def test_reject_reversed_inequality():
    source = ["当 x > 0 时，函数单调递增。"]
    assert _grounded_claim_supported(source[0], source)
    assert not _grounded_claim_supported("当 x < 0 时，函数单调递增。", source)


def test_chapter_range_includes_middle_chapter():
    evidence = {
        str(i): EvidenceReference(str(i), f"第{i}章", "课件", {"page": i}, f"第{i}章内容")
        for i in range(1, 5)
    }
    scope = "第1章至第3章"
    assert not find_scope_gaps(scope, list(evidence.values()))
    assert set(filter_evidence_for_scope(scope, evidence)) == {"1", "2", "3"}


def test_scope_preview_and_missing_chapter(client):
    for value in ("第1-3章", "第一至第三章", "第一章到第三章", "第1、2、3章", "前三章"):
        assert client.get("/api/scope", params={"scope": value}).json()["chapters"] == [1, 2, 3]
    assert find_scope_gaps("第1-3章", [EvidenceReference(
        "a", "第1章", "课件", {}, "内容")])[0]["requested_scope"] == "第2章"


def test_opposite_claim_is_supported_only_as_false():
    draft, validate = _case("true_false", "判断")
    opposite = replace(draft, text="矩阵乘法不满足结合律。", answer=False)
    assert not validate(opposite)
    assert validate(replace(opposite, answer=True))


def test_mode_is_visible(client):
    assert client.get("/api/config/data-processing").json()["model_mode"] == "fake"



def test_long_slide_deck_includes_late_chapters():
    from app.services.focus_service import FocusService
    evidence = {str(i): EvidenceReference(
        str(i), f"第{i}章", "课件", {"page": i}, f"矩阵相关知识点第{i}条。"
    ) for i in range(1, 151)}
    points = FocusService._default_candidates(evidence)
    assert len(points) > 16
    assert any(int(p["evidence_ids"][0]) > 135 for p in points)


def test_scope_preview_handles_chinese_hundreds_and_malformed_input():
    from app.services.focus_service import scope_chapters
    assert scope_chapters("第一百零一章至第一百零三章") == [101, 102, 103]
    assert scope_chapters("第百零零章") == []


def test_choice_answers_must_fit_the_submission_contract():
    draft, validate = _case("multi_select", "多项选择")
    oversized = "矩" * 201
    errors = validate(replace(draft, options=(oversized, *draft.options[1:])))
    assert "options_invalid" in {e.code for e in errors}


def test_demo_prefers_two_whole_statements_over_bisecting_one():
    source = EvidenceChunk("s", "c", "m", 1, "第1章", {"page": 1},
                           "队列按先进先出顺序读写。栈按后进先出顺序读写。")
    draft = FakeModelProvider().generate_json({}, [source], {
        "type_name": "多选", "control": "multi_select", "points_per_question": 2,
        "focus_point": {"explanation": "队列按先进先出顺序读写。"},
    })
    assert set(draft.answer) == {"队列按先进先出顺序读写", "栈按后进先出顺序读写"}
    assert not any(answer in draft.text for answer in draft.answer)
