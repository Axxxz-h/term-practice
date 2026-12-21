from threading import Event, Thread
from time import time
from uuid import uuid4

from sqlalchemy import select

from app.domain.exam import Exam as ExamRecord
from app.domain.exam import ExamBuildJob
from app.domain.material import Material
from app.domain.source_chunk import SourceChunk
from app.services.exam_builder import BUILDER_PROGRESS_VERSION
from app.services.model_provider import FakeModelProvider
from app.worker import reconcile_exam_jobs
from tests.conftest import local_user


class FakeExamQueue:
    def __init__(self):
        self.job_ids = []

    def enqueue(self, job_id: str) -> bool:
        self.job_ids.append(job_id)
        return True


class ValidProvider(FakeModelProvider):
    pass


def prepare_course(client, app, _email="exam@example.edu"):
    user_id = local_user(app)
    course = client.post("/api/courses", json={"name": "线性代数"}).json()
    material_id = str(uuid4())
    chunk_id = str(uuid4())
    now = int(time())
    session = app.state.session_factory()
    session.add(
        Material(
            id=material_id,
            user_id=user_id,
            course_id=course["id"],
            original_name="lecture.pdf",
            normalized_name="lecture.pdf",
            format="pdf",
            content_type="application/pdf",
            size_bytes=10,
            sha256="b" * 64,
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
            unit_key="第1章 矩阵",
            chunk_index=0,
            text="矩阵乘法满足结合律。",
            status="parsed",
            location={"page": 1},
            error_codes=[],
            created_at=now,
        )
    )
    session.commit()
    session.close()
    blueprint = client.post(
        f"/api/courses/{course['id']}/blueprints",
        json={
            "target_score": "2",
            "duration_minutes": 30,
            "exam_scope": "第1章 矩阵",
            "rows": [
                {
                    "type_name": "简答题",
                    "control": "long_text",
                    "scoring_mode": "rubric",
                    "question_count": 1,
                    "points_per_question": "2",
                    "difficulty_percentages": [100, 0, 0],
                    "rubric_criteria": [{"name": "概念说明", "points": "2"}],
                }
            ],
        },
    ).json()
    focus = client.post(
        f"/api/courses/{course['id']}/focus/extract",
        json={"blueprint_version_id": blueprint["id"], "material_version_ids": [material_id]},
    ).json()
    assert focus["points"]
    confirmed = client.post(
        f"/api/courses/{course['id']}/focus/confirm",
        json={
            "draft_version_id": focus["id"],
            "point_ids": [focus["points"][0]["id"]],
            "edits": [],
        },
    ).json()
    return user_id, course, material_id, blueprint, confirmed


def request_exam(client, course, material_id, blueprint, focus, key="same-request"):
    return client.post(
        f"/api/courses/{course['id']}/exams",
        headers={"Idempotency-Key": key},
        json={
            "blueprint_version_id": blueprint["id"],
            "focus_version_id": focus["id"],
            "material_version_ids": [material_id],
        },
    )


def test_same_generation_key_returns_one_durable_exam_job(client, app):
    _, course, material_id, blueprint, focus = prepare_course(client, app)
    queue = FakeExamQueue()
    app.state.exam_queue = queue

    first = request_exam(client, course, material_id, blueprint, focus)
    second = request_exam(client, course, material_id, blueprint, focus)

    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json()["id"] == second.json()["id"]
    assert len(queue.job_ids) == 1


def test_external_model_requires_current_consent_for_new_and_replayed_jobs(client, app):
    _, course, material_id, blueprint, focus = prepare_course(
        client, app, "exam-model-consent@example.edu"
    )
    app.state.exam_queue = FakeExamQueue()

    old_job = request_exam(
        client, course, material_id, blueprint, focus, "before-provider-change"
    )
    assert old_job.status_code == 202

    builder = app.state.exam_builder
    builder.model_data_external = True
    builder.model_provider_label = "校方配置的模型服务"

    replay = request_exam(client, course, material_id, blueprint, focus, "before-provider-change")
    new_job = request_exam(client, course, material_id, blueprint, focus, "after-provider-change")
    provider = FakeModelProvider()
    app.state.model_provider = provider
    already_queued = builder.build(old_job.json()["id"])

    assert replay.status_code == 428
    assert new_job.status_code == 428
    assert already_queued["status"] == "failed"
    assert provider.calls == []


def test_cancelled_build_is_terminal_and_late_provider_response_is_discarded(client, app):
    _, course, material_id, blueprint, focus = prepare_course(
        client, app, "exam-cancel@example.edu"
    )
    app.state.exam_queue = FakeExamQueue()
    created = request_exam(client, course, material_id, blueprint, focus, "cancel-request")
    job_id = created.json()["id"]
    before = client.post(f"/api/courses/{course['id']}/exam-jobs/{job_id}/cancel")
    assert before.status_code == 200

    result = app.state.exam_builder.build(job_id)
    assert result["status"] == "canceled"
    session = app.state.session_factory()
    try:
        assert (
            session.scalar(select(ExamRecord).where(ExamRecord.course_id == course["id"])) is None
        )
        job = session.get(ExamBuildJob, job_id)
        assert job.status == "canceled"
    finally:
        session.close()


def test_cancellation_during_provider_call_discards_late_response(client, app):
    _, course, material_id, blueprint, focus = prepare_course(
        client, app, "exam-cancel-flight@example.edu"
    )
    app.state.exam_queue = FakeExamQueue()
    created = request_exam(client, course, material_id, blueprint, focus, "cancel-in-flight")
    job_id = created.json()["id"]
    started = Event()
    release = Event()

    class BlockingProvider(FakeModelProvider):
        def generate_json(self, schema, evidence_chunks, blueprint_row):
            self.calls.append((schema, list(evidence_chunks), dict(blueprint_row)))
            started.set()
            assert release.wait(timeout=5)
            temporary = FakeModelProvider()
            return temporary.generate_json(schema, evidence_chunks, blueprint_row)

    app.state.model_provider = BlockingProvider()
    result: list[dict] = []
    thread = Thread(
        target=lambda: result.append(app.state.exam_builder.build(job_id, "slow-worker"))
    )
    thread.start()
    assert started.wait(timeout=5)

    canceled = client.post(f"/api/courses/{course['id']}/exam-jobs/{job_id}/cancel")
    assert canceled.status_code == 200
    release.set()
    thread.join(timeout=5)
    assert not thread.is_alive()

    assert result[0]["status"] == "canceled"
    session = app.state.session_factory()
    try:
        assert (
            session.scalar(select(ExamRecord).where(ExamRecord.course_id == course["id"])) is None
        )
        assert session.get(ExamBuildJob, job_id).status == "canceled"
    finally:
        session.close()


def test_failed_question_retries_are_persisted_and_never_publish_partial_exam(client, app):
    _, course, material_id, blueprint, focus = prepare_course(client, app, "exam-retry@example.edu")
    app.state.exam_queue = FakeExamQueue()
    created = request_exam(client, course, material_id, blueprint, focus, "retry-request")
    job_id = created.json()["id"]
    app.state.model_provider = FakeModelProvider(responses=[{"bad": "payload"}] * 4)

    result = app.state.exam_builder.build(job_id)

    assert result["status"] == "failed"
    assert result["gaps"]
    session = app.state.session_factory()
    try:
        assert (
            session.scalar(select(ExamRecord).where(ExamRecord.course_id == course["id"])) is None
        )
        job = session.get(ExamBuildJob, job_id)
        assert job.retry_counts["1"] == 4
        assert "重试 3 次后仍不合格" in result["gaps"][0]["message"]
    finally:
        session.close()


def test_retry_after_failed_build_resumes_best_partial_progress(client, app):
    _, course, material_id, blueprint, focus = prepare_course(
        client, app, "exam-resume@example.edu"
    )
    app.state.exam_queue = FakeExamQueue()
    first = request_exam(client, course, material_id, blueprint, focus, "resume-1").json()
    session = app.state.session_factory()
    try:
        job = session.get(ExamBuildJob, first["id"])
        job.status = "failed"
        job.completed_questions = 1
        job.progress = {
            "builder_version": BUILDER_PROGRESS_VERSION,
            "questions": {"1": {"stub": True}},
        }
        job.gaps = [{"code": "question_generation_failed", "message": "暂时失败"}]
        session.commit()
    finally:
        session.close()

    second = request_exam(client, course, material_id, blueprint, focus, "resume-2")

    assert second.status_code == 202
    assert second.json()["id"] != first["id"]
    assert second.json()["completed_questions"] == 1
    session = app.state.session_factory()
    try:
        resumed = session.get(ExamBuildJob, second.json()["id"])
        assert resumed.progress == {
            "builder_version": BUILDER_PROGRESS_VERSION,
            "questions": {"1": {"stub": True}},
        }
    finally:
        session.close()


def test_valid_build_publishes_one_complete_immutable_exam(client, app):
    _, course, material_id, blueprint, focus = prepare_course(client, app, "exam-valid@example.edu")
    app.state.exam_queue = FakeExamQueue()
    created = request_exam(client, course, material_id, blueprint, focus, "valid-request")
    app.state.model_provider = FakeModelProvider()

    result = app.state.exam_builder.build(created.json()["id"])

    assert result["status"] == "completed"
    exam_response = client.get(f"/api/courses/{course['id']}/exams/{result['exam_id']}")
    assert exam_response.status_code == 200
    assert exam_response.json()["question_count"] == 1
    assert exam_response.json()["status"] == "published"
    latest_response = client.get(f"/api/courses/{course['id']}/exams/latest")
    assert latest_response.status_code == 200
    assert latest_response.json() == exam_response.json()


def test_new_generation_rejects_a_substantively_repeated_recent_paper(client, app):
    _, course, material_id, blueprint, focus = prepare_course(
        client, app, "exam-repeat-content@example.edu"
    )
    app.state.exam_queue = FakeExamQueue()

    first_job = request_exam(client, course, material_id, blueprint, focus, "content-paper-1")
    app.state.model_provider = FakeModelProvider()
    first_result = app.state.exam_builder.build(first_job.json()["id"])
    assert first_result["status"] == "completed"

    second_job = request_exam(client, course, material_id, blueprint, focus, "content-paper-2")
    app.state.model_provider = FakeModelProvider()
    second_result = app.state.exam_builder.build(second_job.json()["id"])

    assert second_result["status"] == "failed"
    assert any("实质重复" in gap["message"] for gap in second_result["gaps"])
    session = app.state.session_factory()
    try:
        assert (
            session.scalar(select(ExamRecord).where(ExamRecord.course_id == course["id"]))
            is not None
        )
        assert len(
            list(session.scalars(select(ExamRecord).where(ExamRecord.course_id == course["id"])))
        ) == 1
    finally:
        session.close()


def test_published_exam_and_result_remain_snapshots_after_course_updates(client, app):
    user_id, course, material_id, blueprint, focus = prepare_course(
        client, app, "exam-snapshot@example.edu"
    )
    app.state.exam_queue = FakeExamQueue()
    app.state.model_provider = FakeModelProvider()
    build_job = request_exam(client, course, material_id, blueprint, focus, "snapshot-paper")
    published = app.state.exam_builder.build(build_job.json()["id"])
    assert published["status"] == "completed"

    exam_response = client.get(f"/api/courses/{course['id']}/exams/{published['exam_id']}")
    assert exam_response.status_code == 200
    exam_snapshot = exam_response.json()
    question = exam_snapshot["questions"][0]
    attempt = client.post(
        f"/api/courses/{course['id']}/exams/{published['exam_id']}/attempts"
    )
    assert attempt.status_code == 201
    attempt_id = attempt.json()["id"]
    assert client.post(
        f"/api/attempts/{attempt_id}/answers",
        json={"question_id": question["id"], "answer": "按定义列出计算步骤。"},
    ).status_code == 200
    assert client.post(
        f"/api/attempts/{attempt_id}/submit",
        headers={"Idempotency-Key": "snapshot-submit"},
    ).status_code == 200
    result_snapshot = client.get(f"/api/attempts/{attempt_id}/result").json()

    updated_blueprint = client.post(
        f"/api/courses/{course['id']}/blueprints",
        json={
            "target_score": "2",
            "duration_minutes": 45,
            "exam_scope": "更新后的第一章范围",
            "rows": [
                {
                    "type_name": "简答题",
                    "control": "long_text",
                    "scoring_mode": "rubric",
                    "question_count": 1,
                    "points_per_question": "2",
                    "difficulty_percentages": [100, 0, 0],
                    "rubric_criteria": [{"name": "更新后的量表", "points": "2"}],
                }
            ],
        },
    )
    assert updated_blueprint.status_code == 201
    assert updated_blueprint.json()["version"] == 2

    session = app.state.session_factory()
    try:
        previous = session.get(Material, material_id)
        previous.is_current = False
        replacement_id = str(uuid4())
        now = int(time())
        session.add(
            Material(
                id=replacement_id,
                user_id=user_id,
                course_id=course["id"],
                original_name="lecture.pdf",
                normalized_name="lecture.pdf",
                format="pdf",
                content_type="application/pdf",
                size_bytes=11,
                sha256="c" * 64,
                object_key=f"test/{replacement_id}.pdf",
                version=2,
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
                id=str(uuid4()),
                material_id=replacement_id,
                unit_key="第1章 更新材料",
                chunk_index=0,
                text="替换后的材料包含新的说明。",
                status="parsed",
                location={"page": 1},
                error_codes=[],
                created_at=now,
            )
        )
        session.commit()
    finally:
        session.close()

    assert client.get(f"/api/courses/{course['id']}/exams/{published['exam_id']}").json() == exam_snapshot
    assert client.get(f"/api/attempts/{attempt_id}/result").json() == result_snapshot


def test_course_scoped_generation_rejects_foreign_material_ids(client, app):
    _, course, _material_id, blueprint, focus = prepare_course(
        client, app, "exam-scope@example.edu"
    )
    response = request_exam(client, course, str(uuid4()), blueprint, focus, "foreign-material")
    assert response.status_code == 404


def test_course_deletion_revokes_exam_and_build_job_access_before_purge(client, app):
    _, course, material_id, blueprint, focus = prepare_course(
        client, app, "exam-course-delete@example.edu"
    )
    app.state.exam_queue = FakeExamQueue()
    key = "delete-revocation"
    created = request_exam(client, course, material_id, blueprint, focus, key)
    app.state.model_provider = FakeModelProvider()
    published = app.state.exam_builder.build(created.json()["id"])
    exam_id = published["exam_id"]
    job_id = created.json()["id"]

    assert client.delete(f"/api/courses/{course['id']}").status_code == 202
    assert client.get(f"/api/courses/{course['id']}/exams/{exam_id}").status_code == 404
    assert client.get(f"/api/courses/{course['id']}/exam-jobs/{job_id}").status_code == 404
    assert client.post(
        f"/api/courses/{course['id']}/exam-jobs/{job_id}/cancel"
    ).status_code == 404
    replay = request_exam(client, course, material_id, blueprint, focus, key)
    assert replay.status_code == 404


def test_worker_reconciliation_preserves_retry_count_and_progress(client, app):
    _, course, material_id, blueprint, focus = prepare_course(
        client, app, "exam-reconcile@example.edu"
    )
    app.state.exam_queue = FakeExamQueue()
    created = request_exam(client, course, material_id, blueprint, focus, "reconcile-request")
    job_id = created.json()["id"]
    session = app.state.session_factory()
    try:
        job = session.get(ExamBuildJob, job_id)
        job.status = "active"
        job.locked_by = "stopped-worker"
        job.lock_expires_at = int(time()) - 1
        job.retry_counts = {"1": 2}
        job.progress = {"questions": {}}
        session.commit()
    finally:
        session.close()

    queued = reconcile_exam_jobs(app.state.session_factory, app.state.exam_queue)

    assert queued == 1
    assert job_id in app.state.exam_queue.job_ids
    session = app.state.session_factory()
    try:
        job = session.get(ExamBuildJob, job_id)
        assert job.status == "queued"
        assert job.retry_counts == {"1": 2}
        assert job.progress == {"questions": {}}
    finally:
        session.close()
