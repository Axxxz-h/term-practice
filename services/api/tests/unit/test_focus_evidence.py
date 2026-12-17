from uuid import uuid4

from app.domain.focus import EvidenceReference, FocusReason, parse_focus_candidates


def _evidence(text: str, unit_key: str = "第1章") -> EvidenceReference:
    return EvidenceReference(
        id=str(uuid4()),
        unit_key=unit_key,
        material_name="lecture.pdf",
        location={"page": 1},
        text=text,
    )


def test_repeated_material_mentions_never_become_teacher_explicit() -> None:
    first = _evidence("向量空间的基是线性无关的生成组。")
    second = _evidence("向量空间的基是线性无关的生成组。", "第2章")

    points = parse_focus_candidates(
        [
            {
                "title": "向量空间的基",
                "chapter": "第1章",
                "explanation": "向量空间的基是线性无关的生成组。",
                "applicable_question_types": ["名词解释"],
                "evidence_ids": [first.id, second.id],
            }
        ],
        {first.id: first, second.id: second},
    )

    assert len(points) == 1
    assert points[0].reason is FocusReason.REPEATED_IN_MATERIAL
    assert points[0].reason is not FocusReason.TEACHER_EXPLICIT
    assert points[0].confirmation_status == "pending"


def test_points_without_valid_source_ids_remain_pending() -> None:
    points = parse_focus_candidates(
        [
            {
                "title": "矩阵秩",
                "chapter": "第3章",
                "explanation": "矩阵秩的定义。",
                "applicable_question_types": ["计算题"],
                "evidence_ids": ["not-a-uuid"],
            }
        ],
        {},
    )

    assert len(points) == 1
    assert points[0].evidence_ids == ()
    assert points[0].confirmation_status == "pending"
    assert points[0].reason is FocusReason.SYSTEM_SUGGESTION


def test_model_cannot_assign_student_confirmed_teacher_reason() -> None:
    source = _evidence("特征值满足特征方程。")
    points = parse_focus_candidates(
        [
            {
                "title": "特征值",
                "chapter": "第1章",
                "explanation": "特征值满足特征方程。",
                "applicable_question_types": [],
                "evidence_ids": [source.id],
                "reason": "teacher_explicit",
            }
        ],
        {source.id: source},
    )

    assert len(points) == 1
    assert points[0].reason is FocusReason.SYSTEM_SUGGESTION
    assert points[0].confirmation_status == "pending"


def test_two_sources_only_count_as_repeated_when_the_point_is_in_both() -> None:
    first = _evidence("向量空间的基是线性无关的生成组。")
    unrelated = _evidence("行列式可以按任意一行展开。", "第2章")
    points = parse_focus_candidates(
        [
            {
                "title": "向量空间的基",
                "chapter": "第1章",
                "explanation": "向量空间的基是线性无关的生成组。",
                "applicable_question_types": [],
                "evidence_ids": [first.id, unrelated.id],
            }
        ],
        {first.id: first, unrelated.id: unrelated},
    )

    assert points[0].reason is FocusReason.SYSTEM_SUGGESTION


def test_non_uuid_evidence_reference_is_rejected_even_if_it_matches_the_lookup() -> None:
    malformed = EvidenceReference(
        id="source-one",
        unit_key="第1章",
        material_name="lecture.pdf",
        location={"page": 1},
        text="矩阵的秩可以通过初等变换求得。",
    )
    points = parse_focus_candidates(
        [
            {
                "title": "矩阵的秩",
                "chapter": "第1章",
                "explanation": "矩阵的秩可以通过初等变换求得。",
                "applicable_question_types": ["计算题"],
                "evidence_ids": ["source-one"],
            }
        ],
        {malformed.id: malformed},
    )

    assert points[0].evidence_ids == ()
    assert "malformed_evidence_id" in points[0].validation_errors


def test_explanation_unsupported_by_cited_text_cannot_be_confirmed() -> None:
    source = _evidence("矩阵乘法满足结合律。")
    points = parse_focus_candidates(
        [
            {
                "title": "矩阵乘法",
                "chapter": "第1章",
                "explanation": "矩阵乘法总是满足交换律。",
                "applicable_question_types": [],
                "evidence_ids": [source.id],
            }
        ],
        {source.id: source},
    )

    assert "explanation_not_supported" in points[0].validation_errors


def test_negation_not_present_in_source_is_not_treated_as_supported() -> None:
    source = _evidence("函数 f 是单射。")
    points = parse_focus_candidates(
        [
            {
                "title": "函数 f",
                "chapter": "第1章",
                "explanation": "函数 f 不是单射。",
                "applicable_question_types": [],
                "evidence_ids": [source.id],
            }
        ],
        {source.id: source},
    )

    assert "explanation_not_supported" in points[0].validation_errors


def test_overlapping_chunks_from_one_position_do_not_count_as_repetition() -> None:
    first = _evidence("矩阵乘法满足结合律。", "page:1")
    overlap = _evidence("矩阵乘法满足结合律。", "page:1")
    points = parse_focus_candidates(
        [
            {
                "title": "矩阵乘法",
                "chapter": "第1章",
                "explanation": "矩阵乘法满足结合律。",
                "applicable_question_types": [],
                "evidence_ids": [first.id, overlap.id],
            }
        ],
        {first.id: first, overlap.id: overlap},
    )

    assert points[0].reason is FocusReason.SYSTEM_SUGGESTION
