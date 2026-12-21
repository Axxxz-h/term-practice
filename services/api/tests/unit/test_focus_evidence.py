from uuid import uuid4

from app.domain.focus import EvidenceReference, FocusReason, parse_focus_candidates
from app.domain.question import EvidenceChunk
from app.services.exam_builder import _focus_candidates
from app.services.focus_service import FocusService, is_boilerplate_text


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


def test_default_focus_candidates_skip_slide_closing_boilerplate() -> None:
    closing = _evidence("Thanks\n感谢聆听", "slide:11")
    content = _evidence("向量空间是线性代数中的基本概念。", "slide:2")

    candidates = FocusService._default_candidates(
        {closing.id: closing, content.id: content}
    )

    assert [item["title"] for item in candidates] == ["向量空间是线性代数中的基本概念。"]
    assert all("感谢聆听" not in item["title"] for item in candidates)
    assert is_boilerplate_text("Thank you for watching!")
    assert is_boilerplate_text("谢谢大家")
    assert not is_boilerplate_text("谢谢函数用于阶乘计算")


def test_default_focus_candidates_skip_bare_chapter_headings() -> None:
    evidence = _evidence(
        "第1章 算法基础\n算法是指解决问题的一系列清晰指令。\n第2章 线性表",
        "slide:1",
    )

    candidates = FocusService._default_candidates({evidence.id: evidence})

    titles = [item["title"] for item in candidates]
    assert "第1章 算法基础" not in titles
    assert "第2章 线性表" not in titles
    assert titles == ["算法是指解决问题的一系列清晰指令。"]


def test_default_focus_candidates_balance_every_uploaded_material() -> None:
    first_sentences = "\n".join(
        f"第一份课件第{i}条：线性空间的维数等于基向量的个数，并满足维数公式。" for i in range(30)
    )
    second = _evidence("第二份课件：特征值是特征多项式的根。", "slide:1")
    second = EvidenceReference(
        id=second.id,
        unit_key=second.unit_key,
        material_name="week-2.pptx",
        location={"page": 1},
        text=second.text,
    )
    large = _evidence(first_sentences, "slide:1")
    large = EvidenceReference(
        id=large.id,
        unit_key=large.unit_key,
        material_name="week-1.pptx",
        location={"page": 1},
        text=large.text,
    )

    candidates = FocusService._default_candidates({large.id: large, second.id: second})

    titles = [item["title"] for item in candidates]
    assert any("特征值" in title for title in titles)
    assert any("线性空间的维数" in title for title in titles)
    assert len(candidates) <= 80


def test_exam_builder_skips_confirmed_focus_point_made_only_of_boilerplate() -> None:
    junk = _evidence("Thanks\n感谢聆听", "slide:11")
    content = _evidence("虚拟环境可以隔离项目依赖。", "slide:3")
    chunk = EvidenceChunk(
        id=junk.id,
        course_id="course-1",
        material_id="material-1",
        material_version=1,
        unit_key=junk.unit_key,
        location=junk.location,
        text=junk.text,
        status="parsed",
    )
    content_chunk = EvidenceChunk(
        id=content.id,
        course_id="course-1",
        material_id="material-1",
        material_version=1,
        unit_key=content.unit_key,
        location=content.location,
        text=content.text,
        status="parsed",
    )
    points = {
        "junk": {
            "id": "junk",
            "title": "Thanks",
            "explanation": "Thanks",
            "evidence_ids": [junk.id],
        },
        "content": {
            "id": "content",
            "title": "虚拟环境的作用",
            "explanation": "虚拟环境可以隔离项目依赖。",
            "evidence_ids": [content.id],
        },
    }

    candidates = _focus_candidates(
        {"type_name": "多项选择"},
        points,
        {junk.id: chunk, content.id: content_chunk},
    )

    assert [item["id"] for item in candidates] == ["content"]


def test_default_exam_candidates_skip_cover_metadata_and_learning_objectives() -> None:
    cover = EvidenceChunk(
        str(uuid4()),
        "course-1",
        "material-1",
        1,
        "page:1",
        {"page": 1},
        "算法分析与设计\n主讲教师：王婧\nteacher@example.edu",
    )
    objectives = EvidenceChunk(
        str(uuid4()),
        "course-1",
        "material-1",
        1,
        "page:6",
        {"page": 6},
        "学习要点:\n• 理解算法的概念。\n• 掌握用C++语言描述算法的方法。",
    )
    definition = EvidenceChunk(
        str(uuid4()),
        "course-1",
        "material-1",
        1,
        "page:7",
        {"page": 7},
        "抽象数据类型是算法的一个数据模型连同定义在该模型上并作为算法构件的一组运算。",
    )
    points = {
        "cover": {
            "id": "cover",
            "title": "算法分析与设计",
            "explanation": "算法分析与设计",
            "evidence_ids": [cover.id],
        },
        "objective": {
            "id": "objective",
            "title": "掌握用C++语言描述算法的方法。",
            "explanation": "掌握用C++语言描述算法的方法。",
            "evidence_ids": [objectives.id],
        },
        "definition": {
            "id": "definition",
            "title": "抽象数据类型",
            "explanation": "抽象数据类型是算法的一个数据模型。",
            "evidence_ids": [definition.id],
        },
    }

    candidates = _focus_candidates(
        {"type_name": "单项选择"},
        points,
        {cover.id: cover, objectives.id: objectives, definition.id: definition},
    )

    assert [item["id"] for item in candidates] == ["definition"]
