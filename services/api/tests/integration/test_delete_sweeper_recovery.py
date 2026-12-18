from time import time
from uuid import uuid4

from sqlalchemy import select

from app.domain.auth import User
from app.domain.deletion import DeletionOutbox, DeletionTombstone
from app.jobs.deletion_sweeper import run_next_deletion, sweep_deletions
from tests.conftest import register_and_login


class EmptyStore:
    def delete_object(self, _key: str) -> None:
        return None


def test_sweeper_recovers_expired_worker_lease_and_ignores_completed(app):
    now = int(time())
    session = app.state.session_factory()
    user = User(email="delete-recovery@example.edu", password_hash="hash", created_at=now)
    session.add(user)
    session.flush()
    stale_id, done_id = str(uuid4()), str(uuid4())
    session.add_all([
        DeletionTombstone(id=stale_id, user_id=user.id, course_id=str(uuid4()), requested_at=now - 2, deadline_at=now + 100, status="processing"),
        DeletionTombstone(id=done_id, user_id=user.id, course_id=str(uuid4()), requested_at=now - 10, deadline_at=now + 100, status="complete", completed_at=now - 1),
    ])
    session.flush()
    session.add_all([
        DeletionOutbox(deletion_id=stale_id, state="processing", attempts=1, created_at=now - 2, updated_at=now - 100, locked_by="dead-worker", lock_expires_at=now - 1),
        DeletionOutbox(deletion_id=done_id, state="complete", attempts=1, created_at=now - 10, updated_at=now - 1),
    ])
    session.commit()
    session.close()

    assert sweep_deletions(app.state.session_factory, clock=lambda: now) == 1
    session = app.state.session_factory()
    try:
        outbox = session.scalar(select(DeletionOutbox).where(DeletionOutbox.deletion_id == stale_id))
        assert outbox.state == "pending"
        assert outbox.locked_by is None
        assert session.scalar(select(DeletionOutbox).where(DeletionOutbox.deletion_id == done_id)).state == "complete"
    finally:
        session.close()


def test_retry_backoff_does_not_block_other_pending_work(client, app):
    register_and_login(client, app, "delete-backoff@example.edu")
    first_course = client.post("/api/courses", json={"name": "等待重试"}).json()
    first_id = client.delete(f"/api/courses/{first_course['id']}").json()["deletion_id"]
    second_course = client.post("/api/courses", json={"name": "可立即清理"}).json()
    second_id = client.delete(f"/api/courses/{second_course['id']}").json()["deletion_id"]
    now = 2_000_000_000
    session = app.state.session_factory()
    try:
        first_outbox = session.scalar(
            select(DeletionOutbox).where(DeletionOutbox.deletion_id == first_id)
        )
        first_outbox.attempts = 2
        first_outbox.updated_at = now
        session.commit()
    finally:
        session.close()

    assert run_next_deletion(
        app.state.session_factory, EmptyStore(), clock=lambda: now + 119
    )
    first_status = client.get(f"/api/deletions/{first_id}").json()
    second_status = client.get(f"/api/deletions/{second_id}").json()
    assert first_status["status"] == "pending"
    assert second_status["status"] == "complete"
    assert run_next_deletion(
        app.state.session_factory, EmptyStore(), clock=lambda: now + 120
    )
    assert client.get(f"/api/deletions/{first_id}").json()["status"] == "complete"
