import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.domain.attempt import Attempt, AttemptAnswer, AttemptResult
from app.domain.blueprint import BlueprintVersion
from app.domain.course import Course
from app.domain.deletion import DeletionOutbox, DeletionTombstone
from app.domain.exam import Exam, ExamBuildJob
from app.domain.focus import FocusEvidenceSnapshot, FocusPoint, FocusVersion
from app.domain.material import Material, MaterialParseJob
from app.domain.question import QuestionRecord
from app.domain.review_item import AttemptScore, QuestionReport, ReviewItem
from app.domain.source_chunk import SourceChunk
from app.jobs.deletion_sweeper import sweep_deletions
from app.jobs.purge_course import purge_course
from app.services.course_service import CourseService
from tests.conftest import register_and_login
from tests.integration.deletion_helpers import add_course_content


class FakeStore:
    def __init__(self, *, fail_once: bool = False) -> None:
        self.deleted: list[str] = []
        self.fail_once = fail_once

    def delete_object(self, key: str) -> None:
        if self.fail_once:
            self.fail_once = False
            raise OSError("storage unavailable with sensitive provider detail")
        self.deleted.append(key)


class FakeQueue:
    def __init__(self, *, fail_once: bool = False) -> None:
        self.cleared: list[str] = []
        self.fail_once = fail_once

    def clear_dispatch(self, job_id: str) -> None:
        if self.fail_once:
            self.fail_once = False
            raise OSError("redis unavailable with sensitive provider detail")
        self.cleared.append(job_id)


class FakeVectorRepository:
    def __init__(self, *, fail_once: bool = False) -> None:
        self.fail_once = fail_once

    def delete_course(self, _course_id: str) -> int:
        if self.fail_once:
            self.fail_once = False
            raise RuntimeError("vector backend secret detail")
        return 0


def _deleted_course(client, app, email: str = "purge-owner@example.edu"):
    user_id = register_and_login(client, app, email)
    course = client.post("/api/courses", json={"name": "待清理课程"}).json()
    content = add_course_content(app, user_id, course["id"])
    response = client.delete(f"/api/courses/{course['id']}")
    assert response.status_code == 202
    assert client.get(f"/api/courses/{course['id']}").status_code == 404
    session = app.state.session_factory()
    try:
        assert session.scalar(
            select(MaterialParseJob).where(MaterialParseJob.material_id == content["material_id"])
        ).status == "canceled"
        assert session.get(ExamBuildJob, content["build_job_id"]).status == "canceled"
    finally:
        session.close()
    return user_id, course, content, response.json()["deletion_id"]


def test_purge_deletes_objects_jobs_and_derived_database_rows(client, app):
    _user_id, course, content, deletion_id = _deleted_course(client, app)
    store, material_queue, exam_queue = FakeStore(), FakeQueue(), FakeQueue()

    result = purge_course(
        app.state.session_factory, deletion_id, store, material_queue, exam_queue,
        clock=lambda: 2_000_000_000,
    )

    assert result["status"] == "complete"
    assert result["jobs_cancelled"] == 2
    assert result["files_deleted"] == 1
    assert result["vectors_deleted"] == 0
    assert result["derived_rows_deleted"] > 0
    assert store.deleted == [content["object_key"]]
    assert material_queue.cleared
    assert content["build_job_id"] in exam_queue.cleared
    status = client.get(f"/api/deletions/{deletion_id}")
    assert status.status_code == 200
    assert status.json()["status"] == "complete"
    assert "敏感课程内容示例" not in status.text
    assert "lecture.pdf" not in status.text
    session = app.state.session_factory()
    try:
        assert session.get(Course, course["id"]) is None
        assert session.scalar(select(Material).where(Material.course_id == course["id"])) is None
        assert session.scalar(select(SourceChunk).where(SourceChunk.text == "敏感课程内容示例")) is None
        assert session.scalar(select(MaterialParseJob).where(MaterialParseJob.material_id == content["material_id"])) is None
        assert session.scalar(select(ExamBuildJob).where(ExamBuildJob.id == content["build_job_id"])) is None
        assert session.get(Exam, content["exam_id"]) is None
        assert session.get(QuestionRecord, content["question_id"]) is None
        assert session.get(Attempt, content["attempt_id"]) is None
        assert session.get(AttemptAnswer, content["attempt_answer_id"]) is None
        assert session.get(AttemptResult, content["attempt_result_id"]) is None
        assert session.get(AttemptScore, content["attempt_score_id"]) is None
        assert session.get(ReviewItem, content["review_item_id"]) is None
        assert session.get(QuestionReport, content["question_report_id"]) is None
        assert session.scalar(select(BlueprintVersion).where(BlueprintVersion.course_id == course["id"])) is None
        assert session.scalar(select(FocusVersion).where(FocusVersion.course_id == course["id"])) is None
        assert session.get(FocusPoint, content["focus_point_id"]) is None
        assert session.get(FocusEvidenceSnapshot, content["focus_evidence_id"]) is None
    finally:
        session.close()


def test_failed_storage_stage_is_persisted_then_retry_finishes(client, app):
    _user_id, course, content, deletion_id = _deleted_course(client, app)
    store = FakeStore(fail_once=True)
    first = purge_course(app.state.session_factory, deletion_id, store, FakeQueue(), FakeQueue())
    assert first["status"] == "pending"
    assert first["stages"]["objects"]["error_code"] == "object_store_delete_failed"
    assert "sensitive" not in str(first)
    session = app.state.session_factory()
    try:
        assert session.get(Course, course["id"]) is not None
    finally:
        session.close()

    second = purge_course(app.state.session_factory, deletion_id, store, FakeQueue(), FakeQueue())
    assert second["status"] == "complete"
    assert store.deleted == [content["object_key"]]


def test_task_vector_and_database_stage_failures_are_retryable(client, app, monkeypatch):
    from app.repos.task_repo import TaskRepository

    error_codes = {
        "tasks": "task_cancel_failed",
        "vectors": "vector_delete_failed",
        "database": "database_purge_failed",
    }
    for stage, error_code in error_codes.items():
        _user_id, _course, _content, deletion_id = _deleted_course(
            client, app, f"purge-{stage}@example.edu"
        )
        queues_fail_once = stage == "tasks"
        vector_repo = FakeVectorRepository(fail_once=stage == "vectors")
        if stage == "database":
            original_delete = TaskRepository.delete_course_rows
            failures_left = 1

            def fail_database_once(repository, course_id, original=original_delete):
                nonlocal failures_left
                if failures_left:
                    failures_left -= 1
                    raise RuntimeError("database secret detail")
                return original(repository, course_id)

            monkeypatch.setattr(TaskRepository, "delete_course_rows", fail_database_once)

        first = purge_course(
            app.state.session_factory,
            deletion_id,
            FakeStore(),
            FakeQueue(fail_once=queues_fail_once),
            FakeQueue(),
            vector_repository=vector_repo,
        )
        assert first["status"] == "pending"
        assert first["stages"][stage]["status"] == "failed"
        assert first["stages"][stage]["error_code"] == error_code
        assert "secret detail" not in str(first)

        second = purge_course(
            app.state.session_factory,
            deletion_id,
            FakeStore(),
            FakeQueue(),
            FakeQueue(),
            vector_repository=vector_repo,
        )
        assert second["status"] == "complete"


def test_sweeper_finds_pending_deletions_without_queue_dispatch(client, app):
    _user_id, _course, _content, deletion_id = _deleted_course(client, app)
    assert sweep_deletions(app.state.session_factory, clock=lambda: 2_000_000_000) == 1
    assert sweep_deletions(app.state.session_factory, clock=lambda: 2_000_000_001) == 1
    pending = app.state.session_factory()
    try:
        from app.domain.deletion import DeletionOutbox

        assert pending.scalar(select(DeletionOutbox).where(DeletionOutbox.deletion_id == deletion_id)).state == "pending"
    finally:
        pending.close()


def test_active_deletion_lease_blocks_duplicate_worker(client, app):
    _user_id, _course, _content, deletion_id = _deleted_course(client, app)
    now = 2_000_000_000
    session = app.state.session_factory()
    try:
        outbox = session.scalar(
            select(DeletionOutbox).where(DeletionOutbox.deletion_id == deletion_id)
        )
        outbox.state = "processing"
        outbox.locked_by = "active-worker"
        outbox.lock_expires_at = now + 100
        tombstone = session.get(DeletionTombstone, deletion_id)
        tombstone.status = "processing"
        session.commit()
    finally:
        session.close()
    store = FakeStore()

    result = purge_course(
        app.state.session_factory,
        deletion_id,
        store,
        worker_id="active-worker",
        clock=lambda: now,
    )

    assert result["status"] == "processing"
    assert store.deleted == []


def test_deletion_status_is_private_to_course_owner(client, app):
    _user_id, _course, _content, deletion_id = _deleted_course(client, app)
    assert client.get(f"/api/deletions/{deletion_id}").status_code == 200
    register_and_login(client, app, "purge-other-owner@example.edu")
    assert client.get(f"/api/deletions/{deletion_id}").status_code == 404


def test_delete_request_rolls_back_access_revocation_and_tasks_together(client, app, monkeypatch):
    user_id = register_and_login(client, app, "purge-rollback@example.edu")
    course = client.post("/api/courses", json={"name": "事务回滚课程"}).json()
    content = add_course_content(app, user_id, course["id"])
    session = app.state.session_factory()

    def fail_commit():
        raise IntegrityError("commit", {}, RuntimeError("database unavailable"))

    monkeypatch.setattr(session, "commit", fail_commit)
    try:
        with pytest.raises(IntegrityError):
            CourseService(session).delete(user_id, course["id"])
    finally:
        session.close()

    verify = app.state.session_factory()
    try:
        assert verify.get(Course, course["id"]).deleted_at is None
        assert verify.scalar(
            select(MaterialParseJob).where(
                MaterialParseJob.material_id == content["material_id"]
            )
        ).status == "queued"
        assert verify.get(ExamBuildJob, content["build_job_id"]).status == "queued"
        assert verify.scalar(
            select(DeletionTombstone).where(DeletionTombstone.course_id == course["id"])
        ) is None
        assert verify.scalar(select(DeletionOutbox)) is None
    finally:
        verify.close()
