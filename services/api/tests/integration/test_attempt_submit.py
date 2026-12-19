from time import time
from uuid import uuid4

from sqlalchemy import func, select

from app.domain.attempt import Attempt, AttemptResult
from app.domain.blueprint import BlueprintVersion
from app.domain.exam import Exam as ExamRecord
from app.domain.focus import FocusVersion
from app.domain.question import QuestionRecord
from tests.conftest import local_user


def _fixture(app, user_id: str, *, timer_enabled: bool = True) -> tuple[str, str, str]:
    session = app.state.session_factory()
    try:
        from app.domain.course import Course

        course = Course(id=str(uuid4()), user_id=user_id, name="作答测试", created_at=int(time()))
        session.add(course)
        blueprint_payload = {
            "target_score": "2",
            "duration_minutes": 1,
            "timer_enabled": timer_enabled,
            "rows": [
                {
                    "type_name": "短文本",
                    "control": "short_text",
                    "scoring_mode": "automatic",
                    "question_count": 1,
                    "points_per_question": "2",
                    "difficulty_percentages": [100, 0, 0],
                }
            ],
        }
        blueprint = BlueprintVersion(
            id=str(uuid4()),
            course_id=course.id,
            user_id=user_id,
            version=1,
            status="validated",
            payload=blueprint_payload,
            validation={"valid": True},
            created_at=int(time()),
        )
        focus = FocusVersion(
            id=str(uuid4()),
            course_id=course.id,
            user_id=user_id,
            blueprint_version_id=blueprint.id,
            version=1,
            status="confirmed",
            exam_scope="",
            material_version_ids=[],
            gaps=[],
            created_at=int(time()),
        )
        exam = ExamRecord(
            id=str(uuid4()),
            course_id=course.id,
            user_id=user_id,
            blueprint_version_id=blueprint.id,
            focus_version_id=focus.id,
            generation_key=str(uuid4()),
            status="published",
            total_score="2",
            question_count=1,
            payload={"simulation": True, "blueprint": blueprint_payload},
            created_at=int(time()),
        )
        question = QuestionRecord(
            id=str(uuid4()),
            exam_id=exam.id,
            number=1,
            type_name="短文本",
            control="short_text",
            scoring_mode="automatic",
            text="请写出答案",
            points="2",
            difficulty="基础",
            options=[],
            answer="参考答案",
            explanation="依据材料",
            focus_id="focus-1",
            rubric=[],
            evidence=[],
            fingerprint=str(uuid4()),
        )
        session.add_all([course, blueprint, focus, exam, question])
        session.commit()
        return course.id, exam.id, question.id
    finally:
        session.close()


def test_attempt_timer_versions_idempotency_and_expiry(client, app):
    user_id = local_user(app)
    course_id, exam_id, question_id = _fixture(app, user_id)
    started = client.post(f"/api/courses/{course_id}/exams/{exam_id}/attempts")
    assert started.status_code == 201
    attempt = started.json()
    assert attempt["deadline_at"] == attempt["started_at"] + 60
    attempt_id = attempt["id"]

    first = client.post(
        f"/api/attempts/{attempt_id}/answers",
        json={"question_id": question_id, "answer": "第一版"},
    )
    assert first.status_code == 200
    assert first.json()["version"] == 1
    same = client.post(
        f"/api/attempts/{attempt_id}/answers",
        json={"question_id": question_id, "answer": "第一版"},
    )
    assert same.status_code == 200
    assert same.json()["version"] == 1
    second = client.post(
        f"/api/attempts/{attempt_id}/answers",
        json={"question_id": question_id, "answer": "第二版"},
    )
    assert second.status_code == 200
    assert second.json()["version"] == 2

    submit = client.post(
        f"/api/attempts/{attempt_id}/submit",
        headers={"Idempotency-Key": "submit-1"},
    )
    assert submit.status_code == 200
    repeated = client.post(
        f"/api/attempts/{attempt_id}/submit",
        headers={"Idempotency-Key": "submit-1"},
    )
    assert repeated.status_code == 200
    assert repeated.json() == submit.json()

    session = app.state.session_factory()
    try:
        assert session.scalar(select(func.count(AttemptResult.id))) == 1
        assert session.scalar(select(Attempt).where(Attempt.id == attempt_id)).status == "submitted"
    finally:
        session.close()


def test_expired_attempt_freezes_server_answers_and_rejects_late_draft(client, app):
    user_id = local_user(app)
    course_id, exam_id, question_id = _fixture(app, user_id)
    started = client.post(f"/api/courses/{course_id}/exams/{exam_id}/attempts")
    attempt_id = started.json()["id"]
    saved = client.post(
        f"/api/attempts/{attempt_id}/answers",
        json={"question_id": question_id, "answer": "服务端已收到"},
    )
    assert saved.status_code == 200
    session = app.state.session_factory()
    try:
        row = session.get(Attempt, attempt_id)
        expired_deadline = int(time()) - 1
        row.deadline_at = expired_deadline
        session.commit()
    finally:
        session.close()

    refreshed = client.get(f"/api/attempts/{attempt_id}")
    assert refreshed.status_code == 200
    assert refreshed.json()["status"] == "submitted"
    assert refreshed.json()["deadline_at"] == expired_deadline
    assert refreshed.json()["answers"][0]["answer"] == "服务端已收到"
    late = client.post(
        f"/api/attempts/{attempt_id}/answers",
        json={"question_id": question_id, "answer": "本机迟到草稿"},
    )
    assert late.status_code == 409
    result = client.post(
        f"/api/attempts/{attempt_id}/submit",
        headers={"Idempotency-Key": "expiry-submit"},
    )
    assert result.status_code == 200
    payload = result.json()
    assert payload["timed_out"] is True
    assert payload["answered_count"] == 1
    assert payload["answers"][0]["answer"] == "服务端已收到"


def test_attempt_rejects_oversized_unicode_answers(client, app):
    user_id = local_user(app)
    course_id, exam_id, question_id = _fixture(app, user_id)
    attempt_id = client.post(f"/api/courses/{course_id}/exams/{exam_id}/attempts").json()["id"]
    response = client.post(
        f"/api/attempts/{attempt_id}/answers",
        json={"question_id": question_id, "answer": "中" * 2001},
    )
    assert response.status_code == 422
    session = app.state.session_factory()
    try:
        assert session.scalar(select(func.count(AttemptResult.id))) == 0
    finally:
        session.close()


def test_unknown_attempt_returns_not_found(client, app):
    local_user(app)
    assert client.get("/api/attempts/does-not-exist").status_code == 404
    assert client.post(
        "/api/attempts/does-not-exist/answers", json={"question_id": "q", "answer": "x"}
    ).status_code == 404


def test_course_deletion_revokes_attempt_and_review_access_before_purge(client, app):
    user_id = local_user(app)
    course_id, exam_id, question_id = _fixture(app, user_id)
    attempt_id = client.post(f"/api/courses/{course_id}/exams/{exam_id}/attempts").json()["id"]
    assert client.post(
        f"/api/attempts/{attempt_id}/answers",
        json={"question_id": question_id, "answer": "保留在服务端的答案"},
    ).status_code == 200

    deletion = client.delete(f"/api/courses/{course_id}")
    assert deletion.status_code == 202
    session = app.state.session_factory()
    try:
        assert session.get(Attempt, attempt_id) is not None
    finally:
        session.close()

    assert client.post(f"/api/courses/{course_id}/exams/{exam_id}/attempts").status_code == 404
    assert client.get(f"/api/attempts/{attempt_id}").status_code == 404
    assert client.post(
        f"/api/attempts/{attempt_id}/answers",
        json={"question_id": question_id, "answer": "删除后尝试写入"},
    ).status_code == 404
    assert client.post(
        f"/api/attempts/{attempt_id}/submit", headers={"Idempotency-Key": "deleted-course"}
    ).status_code == 404
    assert client.get(f"/api/attempts/{attempt_id}/result").status_code == 404
    assert client.post(
        f"/api/attempts/{attempt_id}/review-items",
        json={"question_id": question_id, "reason": "manual"},
    ).status_code == 404
    assert client.post(
        f"/api/attempts/{attempt_id}/self-check",
        json={"question_id": question_id, "checks": [True]},
    ).status_code == 404
    assert client.post(
        f"/api/attempts/{attempt_id}/questions/{question_id}/report",
        json={"reason": "已删除课程", "exclude_from_attempt_score": False},
    ).status_code == 404


def test_active_attempt_resumes_and_start_is_idempotent(client, app):
    user_id = local_user(app)
    course_id, exam_id, question_id = _fixture(app, user_id)
    assert client.get(f"/api/courses/{course_id}/attempts/active").json() is None

    first = client.post(f"/api/courses/{course_id}/exams/{exam_id}/attempts")
    assert first.status_code == 201
    attempt_id = first.json()["id"]
    assert client.post(
        f"/api/attempts/{attempt_id}/answers",
        json={"question_id": question_id, "answer": "自动保存的答案"},
    ).status_code == 200

    active = client.get(f"/api/courses/{course_id}/attempts/active")
    assert active.status_code == 200
    assert active.json()["id"] == attempt_id
    assert active.json()["status"] == "in_progress"

    resumed = client.post(f"/api/courses/{course_id}/exams/{exam_id}/attempts")
    assert resumed.status_code == 201
    assert resumed.json()["id"] == attempt_id
    assert resumed.json()["answers"][0]["answer"] == "自动保存的答案"

    assert client.post(
        f"/api/attempts/{attempt_id}/submit", headers={"Idempotency-Key": "submit-active"}
    ).status_code == 200
    assert client.get(f"/api/courses/{course_id}/attempts/active").json() is None


def test_active_attempt_unknown_course_returns_not_found(client, app):
    local_user(app)
    assert client.get("/api/courses/does-not-exist/attempts/active").status_code == 404
