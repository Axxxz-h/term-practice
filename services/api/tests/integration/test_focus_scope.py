from time import time
from uuid import uuid4

from app.domain.material import Material
from app.domain.source_chunk import SourceChunk
from tests.conftest import local_user


def _valid_blueprint_payload(scope: str) -> dict:
    return {
        "target_score": "2",
        "duration_minutes": 60,
        "exam_scope": scope,
        "rows": [
            {
                "type_name": "简答题",
                "control": "long_text",
                "scoring_mode": "rubric",
                "question_count": 1,
                "points_per_question": "2",
                "difficulty_percentages": [60, 30, 10],
                "rubric_criteria": [{"name": "概念说明", "points": "2"}],
            }
        ],
    }


def _add_source(
    app,
    user_id: str,
    course_id: str,
    *,
    text: str,
    unit_key: str = "第1章",
    status: str = "parsed",
) -> str:
    session = app.state.session_factory()
    material_id = str(uuid4())
    chunk_id = str(uuid4())
    now = int(time())
    session.add(
        Material(
            id=material_id,
            user_id=user_id,
            course_id=course_id,
            original_name="lecture.pdf",
            normalized_name="lecture.pdf",
            format="pdf",
            content_type="application/pdf",
            size_bytes=100,
            sha256="a" * 64,
            object_key=f"test/{material_id}.pdf",
            version=1,
            is_current=True,
            status="completed",
            total_units=1,
            parsed_units=1,
            needs_confirmation_units=0,
            failed_units=0,
            created_at=now,
            updated_at=now,
        )
    )
    session.add(
        SourceChunk(
            id=chunk_id,
            material_id=material_id,
            unit_key=unit_key,
            chunk_index=0,
            text=text,
            status=status,
            location={"page": 1},
            error_codes=[],
            created_at=now,
        )
    )
    session.commit()
    session.close()
    return material_id


def test_uncovered_exam_scope_is_a_gap_and_cannot_create_scope_text(client, app) -> None:
    user_id = local_user(app)
    course = client.post("/api/courses", json={"name": "线性代数"}).json()
    material_id = _add_source(
        app,
        user_id,
        course["id"],
        text="矩阵乘法满足结合律，但通常不满足交换律。",
        unit_key="第1章 矩阵基础",
    )
    blueprint = client.post(
        f"/api/courses/{course['id']}/blueprints",
        json=_valid_blueprint_payload("第9章 机器学习模型"),
    ).json()

    response = client.post(
        f"/api/courses/{course['id']}/focus/extract",
        json={
            "blueprint_version_id": blueprint["id"],
            "material_version_ids": [material_id],
        },
    )

    assert response.status_code == 201
    result = response.json()
    assert result["gaps"]
    assert any("第9章" in gap["requested_scope"] for gap in result["gaps"])
    assert result["points"] == []
    assert all("机器学习模型" not in point["explanation"] for point in result["points"])
    assert (
        client.post(
            f"/api/courses/{course['id']}/focus/confirm",
            json={"draft_version_id": result["id"], "point_ids": [str(uuid4())], "edits": []},
        ).status_code
        == 409
    )


def test_student_teacher_confirmation_is_saved_in_an_immutable_focus_version(client, app) -> None:
    user_id = local_user(app)
    course = client.post("/api/courses", json={"name": "线性代数"}).json()
    material_id = _add_source(
        app,
        user_id,
        course["id"],
        text="矩阵的秩等于其非零子式的最高阶数。初等行变换不改变矩阵的秩。",
        unit_key="第2章 矩阵的秩",
    )
    blueprint = client.post(
        f"/api/courses/{course['id']}/blueprints",
        json=_valid_blueprint_payload("第2章 矩阵的秩"),
    ).json()
    draft = client.post(
        f"/api/courses/{course['id']}/focus/extract",
        json={
            "blueprint_version_id": blueprint["id"],
            "material_version_ids": [material_id],
        },
    ).json()
    point = next(item for item in draft["points"] if item["title"].startswith("矩阵"))
    point_without_priority_edit = next(
        item for item in draft["points"] if item["id"] != point["id"]
    )

    confirmed = client.post(
        f"/api/courses/{course['id']}/focus/confirm",
        json={
            "draft_version_id": draft["id"],
            "point_ids": [point["id"], point_without_priority_edit["id"]],
            "edits": [
                {
                    "point_id": point["id"],
                    "priority": "priority",
                    "reason": "teacher_explicit",
                },
                {"point_id": point_without_priority_edit["id"], "reason": "teacher_explicit"},
            ],
        },
    )

    assert confirmed.status_code == 201
    snapshot = confirmed.json()
    assert snapshot["status"] == "confirmed"
    snapshots_by_title = {item["title"]: item for item in snapshot["points"]}
    assert snapshots_by_title[point["title"]]["priority"] == "priority"
    assert snapshots_by_title[point_without_priority_edit["title"]]["priority"] == "normal"
    assert all(item["reason"] == "teacher_explicit" for item in snapshot["points"])
    assert all(item["teacher_confirmation"] is True for item in snapshot["points"])
    assert all(item["evidence"][0]["available"] is True for item in snapshot["points"])
    archived = client.get(f"/api/courses/{course['id']}/focus/{snapshot['version']}").json()
    assert archived == snapshot
    latest = client.get(f"/api/courses/{course['id']}/focus/latest").json()
    assert latest == snapshot

    from app.services.focus_service import FocusService

    session = app.state.session_factory()
    try:
        eligible = FocusService(session).require_confirmed_version(
            user_id, course["id"], snapshot["version"]
        )
        assert all(item["teacher_confirmation"] is True for item in eligible["points"])
    finally:
        session.close()


def test_unparsed_sources_cannot_become_confirmed_focus(client, app) -> None:
    user_id = local_user(app)
    course = client.post("/api/courses", json={"name": "离散数学"}).json()
    material_id = _add_source(
        app,
        user_id,
        course["id"],
        text="无法确认的扫描页面内容。",
        unit_key="第1章 集合",
        status="needs_confirmation",
    )
    blueprint = client.post(
        f"/api/courses/{course['id']}/blueprints",
        json=_valid_blueprint_payload("第1章 集合"),
    ).json()

    response = client.post(
        f"/api/courses/{course['id']}/focus/extract",
        json={
            "blueprint_version_id": blueprint["id"],
            "material_version_ids": [material_id],
        },
    )

    assert response.status_code == 201
    assert response.json()["points"] == []
    assert response.json()["gaps"]


def test_focus_draft_cannot_be_confirmed_after_its_source_becomes_unreadable(client, app) -> None:
    user_id = local_user(app)
    course = client.post("/api/courses", json={"name": "概率论"}).json()
    material_id = _add_source(
        app,
        user_id,
        course["id"],
        text="条件概率由联合概率除以条件事件概率得到。",
        unit_key="第2章 条件概率",
    )
    blueprint = client.post(
        f"/api/courses/{course['id']}/blueprints",
        json=_valid_blueprint_payload("第2章 条件概率"),
    ).json()
    draft = client.post(
        f"/api/courses/{course['id']}/focus/extract",
        json={"blueprint_version_id": blueprint["id"], "material_version_ids": [material_id]},
    ).json()
    assert draft["points"]

    session = app.state.session_factory()
    try:
        source = session.query(SourceChunk).filter_by(material_id=material_id).one()
        source.status = "needs_confirmation"
        session.commit()
    finally:
        session.close()

    response = client.post(
        f"/api/courses/{course['id']}/focus/confirm",
        json={
            "draft_version_id": draft["id"],
            "point_ids": [draft["points"][0]["id"]],
            "edits": [],
        },
    )

    assert response.status_code == 409


def test_confirmed_focus_keeps_its_original_evidence_snapshot(client, app) -> None:
    user_id = local_user(app)
    course = client.post("/api/courses", json={"name": "高等数学"}).json()
    material_id = _add_source(
        app,
        user_id,
        course["id"],
        text="连续函数在闭区间上一定有界。",
        unit_key="第1章 连续函数",
    )
    blueprint = client.post(
        f"/api/courses/{course['id']}/blueprints",
        json=_valid_blueprint_payload("第1章 连续函数"),
    ).json()
    draft = client.post(
        f"/api/courses/{course['id']}/focus/extract",
        json={"blueprint_version_id": blueprint["id"], "material_version_ids": [material_id]},
    ).json()
    confirmed = client.post(
        f"/api/courses/{course['id']}/focus/confirm",
        json={
            "draft_version_id": draft["id"],
            "point_ids": [draft["points"][0]["id"]],
            "edits": [],
        },
    ).json()
    original_text = confirmed["points"][0]["evidence"][0]["text"]

    session = app.state.session_factory()
    try:
        source = session.query(SourceChunk).filter_by(material_id=material_id).one()
        source.text = "后来重新解析得到的不同文字。"
        source.status = "failed"
        session.commit()
    finally:
        session.close()

    archived = client.get(f"/api/courses/{course['id']}/focus/{confirmed['version']}").json()
    assert archived["points"][0]["evidence"][0]["text"] == original_text
    assert archived["points"][0]["evidence"][0]["available"] is False

def test_local_recall_uses_only_confirmed_current_text(client, app):
    uid = local_user(app)
    for status in ("parsed", "needs_confirmation"):
        cid = client.post("/api/courses", json={"name": status}).json()["id"]
        _add_source(app, uid, cid, text="矩阵乘法满足结合律。", status=status)
        cards = client.get(f"/api/courses/{cid}/recall").json()
        if status == "parsed":
            assert cards[0]["text"] == "矩阵乘法满足结合律。"
            assert cards[0]["source"] == "lecture.pdf · 第1章"
        else:
            assert cards == []
