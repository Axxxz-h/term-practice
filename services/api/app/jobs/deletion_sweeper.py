from time import time

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.domain.deletion import DeletionOutbox, DeletionTombstone
from app.jobs.purge_course import purge_course

RETRY_BASE_SECONDS = 60
RETRY_MAX_SECONDS = 15 * 60


def retry_delay_seconds(attempts: int) -> int:
    if attempts <= 0:
        return 0
    return min(RETRY_BASE_SECONDS * (2 ** min(attempts - 1, 4)), RETRY_MAX_SECONDS)


def sweep_deletions(session_factory: sessionmaker, clock=time) -> int:
    now = int(clock())
    with session_factory() as db:
        expired = list(
            db.scalars(
                select(DeletionOutbox).where(
                    DeletionOutbox.state == "processing",
                    DeletionOutbox.lock_expires_at.is_not(None),
                    DeletionOutbox.lock_expires_at <= now,
                )
            )
        )
        for outbox in expired:
            outbox.state = "pending"
            outbox.updated_at = now
            outbox.locked_by = None
            outbox.lock_expires_at = None
            tombstone = db.get(DeletionTombstone, outbox.deletion_id)
            if tombstone is not None and tombstone.sla_breached_at is None:
                tombstone.status = "pending"
        db.commit()
        return int(
            db.scalar(
                select(DeletionOutbox.id).where(DeletionOutbox.state == "pending").limit(1)
            )
            is not None
        )


def run_next_deletion(
    session_factory: sessionmaker,
    object_store,
    material_queue=None,
    exam_queue=None,
    clock=time,
    worker_id: str | None = None,
) -> bool:
    now = int(clock())
    with session_factory() as db:
        pending = list(
            db.scalars(
                select(DeletionOutbox)
                .where(DeletionOutbox.state == "pending")
                .order_by(DeletionOutbox.created_at)
            )
        )
        deletion_id = next(
            (
                outbox.deletion_id
                for outbox in pending
                if outbox.updated_at + retry_delay_seconds(outbox.attempts) <= now
            ),
            None,
        )
    if deletion_id is None:
        return False
    purge_course(
        session_factory,
        deletion_id,
        object_store,
        material_queue,
        exam_queue,
        worker_id=worker_id,
        clock=clock,
    )
    return True
