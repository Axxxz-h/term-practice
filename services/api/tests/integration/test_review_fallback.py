from time import time
from uuid import uuid4

from app.domain.blueprint import BlueprintVersion
from app.domain.exam import Exam as ExamRecord
from app.domain.focus import FocusVersion
from app.domain.question import QuestionRecord
from app.repos.question_report_repo import QuestionReportRepository
from tests.conftest import local_user


def _fixture(
    app, user_id: str, *, control: str, answer: object, options: list[str] | None = None
) -> tuple[str, str, str]:
    session = app.state.session_factory()
    from app.domain.course import Course

    now = int(time())
    course = Course(id=str(uuid4()), user_id=user_id, name="评分测试", created_at=now)
    blueprint_payload = {
        "target_score": "2",
        "duration_minutes": 30,
        "timer_enabled": False,
        "rows": [
            {
                "type_name": "题目",
                "control": control,
                "scoring_mode": "automatic"
                if control in {"single_choice", "numeric_text"}
                else "rubric",
                "question_count": 1,
                "points_per_question": "2",
                "difficulty_percentages": [100, 0, 0],
                **(
                    {"numeric_unit": "m", "numeric_tolerance": "0.02"}
                    if control == "numeric_text"
                    else {}
                ),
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
        created_at=now,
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
        created_at=now,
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
        created_at=now,
    )
    question = QuestionRecord(
        id=str(uuid4()),
        exam_id=exam.id,
        number=1,
        type_name="题目",
        control=control,
        scoring_mode=blueprint_payload["rows"][0]["scoring_mode"],
        text="请作答",
        points="2",
        difficulty="基础",
        options=options or [],
        answer=answer,
        explanation="解析",
        focus_id="focus-1",
        rubric=[{"name": "采分点", "points": "2"}] if control == "long_text" else [],
        evidence=[{"source_chunk_id": "source-1", "location": {"page": 1}}],
        fingerprint="fingerprint-review-1",
    )
    session.add_all([course, blueprint, focus, exam, question])
    session.commit()
    session.close()
    return course.id, exam.id, question.id


def test_wrong_objective_answer_creates_score_and_review_item(client, app):
    user_id = local_user(app)
    course_id, exam_id, question_id = _fixture(
        app, user_id, control="single_choice", answer="A", options=["A", "B"]
    )
    attempt = client.post(f"/api/courses/{course_id}/exams/{exam_id}/attempts").json()
    assert (
        client.post(
            f"/api/attempts/{attempt['id']}/answers",
            json={"question_id": question_id, "answer": "B"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/attempts/{attempt['id']}/submit", headers={"Idempotency-Key": "review-submit"}
        ).status_code
        == 200
    )
    result = client.get(f"/api/attempts/{attempt['id']}/result")
    assert result.status_code == 200
    payload = result.json()
    score = payload["scores"][0]
    assert score["points_awarded"] == "0"
    assert payload["review_items"][0]["review_reason"] == "objective_wrong"
    assert payload["result"]["answers"][0]["answer"] == "B"
    assert score["source_evidence_ids"] == [
        {"source_chunk_id": "source-1", "location": {"page": 1}}
    ]
    assert score["text"] == "请作答"
    assert score["control"] == "single_choice"
    assert score["options"] == ["A", "B"]
    assert score["reference_answer"] == "A"
    assert score["explanation"] == "解析"
    assert score["user_answer"] == "B"
    assert score["evidence"] == [{"source_chunk_id": "source-1", "location": {"page": 1}}]
    latest = client.get(f"/api/courses/{course_id}/attempts/latest")
    assert latest.status_code == 200
    assert latest.json()["id"] == attempt["id"]


def test_exam_and_attempt_do_not_leak_explanation_or_answers_before_submission(client, app):
    user_id = local_user(app)
    course_id, exam_id, _question_id = _fixture(
        app, user_id, control="single_choice", answer="A", options=["A", "B"]
    )
    exam = client.get(f"/api/courses/{course_id}/exams/{exam_id}").json()
    exam_question = exam["questions"][0]
    assert "explanation" not in exam_question
    assert "answer" not in exam_question
    assert "reference_answer" not in exam_question

    attempt = client.post(f"/api/courses/{course_id}/exams/{exam_id}/attempts").json()
    assert client.get(f"/api/courses/{course_id}/attempts/latest").json() is None
    detail = client.get(f"/api/attempts/{attempt['id']}").json()
    attempt_question = detail["questions"][0]
    assert "explanation" not in attempt_question
    assert "answer" not in attempt_question
    assert "reference_answer" not in attempt_question
    blocked = client.get(f"/api/attempts/{attempt['id']}/result")
    assert blocked.status_code == 409


def test_subjective_provider_unavailable_needs_self_check_before_review_item(client, app):
    user_id = local_user(app)
    course_id, exam_id, question_id = _fixture(app, user_id, control="long_text", answer="参考")
    attempt = client.post(f"/api/courses/{course_id}/exams/{exam_id}/attempts").json()
    client.post(
        f"/api/attempts/{attempt['id']}/answers",
        json={"question_id": question_id, "answer": "我的答案"},
    )
    client.post(
        f"/api/attempts/{attempt['id']}/submit", headers={"Idempotency-Key": "subjective-submit"}
    )
    result = client.get(f"/api/attempts/{attempt['id']}/result").json()
    assert result["scores"][0]["status"] == "needs_review"
    assert result["review_items"] == []
    assert result["result"]["answers"][0]["answer"] == "我的答案"
    created = client.post(
        f"/api/attempts/{attempt['id']}/self-check",
        json={"question_id": question_id, "checks": [False]},
    )
    assert created.status_code == 200
    assert created.json()["self_awarded_points"] == "0"
    assert created.json()["needs_review"] is True
    assert (
        client.get(f"/api/attempts/{attempt['id']}/result").json()["review_items"][0][
            "review_reason"
        ]
        == "self_check"
    )
    all_checked = client.post(
        f"/api/attempts/{attempt['id']}/self-check",
        json={"question_id": question_id, "checks": [True]},
    )
    assert all_checked.json()["self_awarded_points"] == "2"
    assert client.get(f"/api/attempts/{attempt['id']}/result").json()["review_items"] == []


def test_question_report_can_exclude_current_reference_score_and_blocks_future_generation(
    client, app
):
    user_id = local_user(app)
    course_id, exam_id, question_id = _fixture(
        app, user_id, control="single_choice", answer="A", options=["A", "B"]
    )
    attempt = client.post(f"/api/courses/{course_id}/exams/{exam_id}/attempts").json()
    reported = client.post(
        f"/api/attempts/{attempt['id']}/questions/{question_id}/report",
        json={"reason": "题目答案有误", "exclude_from_attempt_score": True},
    )
    assert reported.status_code == 201
    assert reported.json()["exclude_from_attempt_score"] is True
    repeated_report = client.post(
        f"/api/attempts/{attempt['id']}/questions/{question_id}/report",
        json={"reason": "补充说明", "exclude_from_attempt_score": False},
    )
    assert repeated_report.json()["exclude_from_attempt_score"] is True
    assert QuestionReportRepository(app.state.session_factory).is_blocked(
        "fingerprint-review-1", course_id
    )
    client.post(
        f"/api/attempts/{attempt['id']}/answers", json={"question_id": question_id, "answer": "A"}
    )
    client.post(
        f"/api/attempts/{attempt['id']}/submit", headers={"Idempotency-Key": "report-submit"}
    )
    score = client.get(f"/api/attempts/{attempt['id']}/result").json()["scores"][0]
    assert score["excluded"] is True


def test_numeric_attempt_uses_blueprint_unit_and_tolerance(client, app):
    user_id = local_user(app)
    course_id, exam_id, question_id = _fixture(app, user_id, control="numeric_text", answer="10")
    attempt = client.post(f"/api/courses/{course_id}/exams/{exam_id}/attempts").json()
    client.post(
        f"/api/attempts/{attempt['id']}/answers",
        json={"question_id": question_id, "answer": "9.99 m"},
    )
    client.post(
        f"/api/attempts/{attempt['id']}/submit", headers={"Idempotency-Key": "numeric-submit"}
    )
    score = client.get(f"/api/attempts/{attempt['id']}/result").json()["scores"][0]
    assert score["status"] == "graded"
    assert score["points_awarded"] == "2"


def test_course_review_can_be_mastered_and_restored(client, app):
    course, exam, q = _fixture(app, local_user(app), control="single_choice",
                               answer="甲", options=["甲", "乙"])
    attempt = client.post(f"/api/courses/{course}/exams/{exam}/attempts").json()["id"]
    base = f"/api/attempts/{attempt}"
    deck = f"/api/courses/{course}/review"
    assert client.get(deck).json() == []
    client.post(base + "/answers", json={"question_id": q, "answer": "乙"})
    client.post(base + "/submit", headers={"Idempotency-Key": "submit"})
    client.get(base + "/result")
    items = client.get(deck).json()
    assert items[0]["reference_answer"] == "甲"
    assert client.post(deck + "/" + q, json={"mastered": True}).status_code == 200
    assert client.get(deck).json()[0]["mastered"] is True
    assert not client.get(base + "/result").json()["review_items"]
    client.post(deck + "/" + q, json={"mastered": False})
    assert client.get(base + "/result").json()["review_items"]
