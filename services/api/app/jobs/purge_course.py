import logging
import socket
from time import time
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.domain.deletion import (
    DELETION_STAGE_NAMES,
    DeletionOutbox,
    DeletionStage,
    DeletionTombstone,
)
from app.repos.object_store_repo import ObjectStoreRepository
from app.repos.task_repo import TaskRepository
from app.repos.vector_repo import VectorRepository
from app.services.deletion_manifest import deletion_snapshot, ensure_stages

logger = logging.getLogger(__name__)
LEASE_SECONDS = 300


def enqueue_course_purge(db: Session, tombstone: DeletionTombstone) -> None:
    """Persist a content-free purge request for the later deletion worker to process."""
    db.add(
        DeletionOutbox(
            deletion_id=tombstone.id,
            state="pending",
            attempts=0,
            created_at=tombstone.requested_at,
            updated_at=tombstone.requested_at,
        )
    )
    for stage in DELETION_STAGE_NAMES:
        db.add(
            DeletionStage(
                id=str(uuid4()),
                deletion_id=tombstone.id,
                stage=stage,
                status="pending",
                attempts=0,
                items_deleted=0,
                updated_at=tombstone.requested_at,
            )
        )


def purge_course(
    session_factory: sessionmaker,
    deletion_id: str,
    object_store,
    material_queue=None,
    exam_queue=None,
    vector_repository: VectorRepository | None = None,
    worker_id: str | None = None,
    clock=time,
) -> dict:
    now = int(clock())
    worker = worker_id or f"deletion-{socket.gethostname()}"
    with session_factory() as db:
        outbox = db.scalar(
            select(DeletionOutbox)
            .where(DeletionOutbox.deletion_id == deletion_id)
            .with_for_update()
        )
        tombstone = db.get(DeletionTombstone, deletion_id)
        if outbox is None or tombstone is None:
            return {"deletion_id": deletion_id, "status": "not_found", "stages": {}}
        if outbox.state == "complete":
            return deletion_snapshot(db, deletion_id) or {
                "deletion_id": deletion_id,
                "status": "complete",
                "stages": {},
            }
        if (
            outbox.state == "processing"
            and outbox.lock_expires_at is not None
            and outbox.lock_expires_at > now
        ):
            return deletion_snapshot(db, deletion_id) or {
                "deletion_id": deletion_id,
                "status": "processing",
                "stages": {},
            }
        outbox.state = "processing"
        outbox.attempts += 1
        outbox.updated_at = now
        outbox.locked_by = worker
        outbox.lock_expires_at = now + LEASE_SECONDS
        outbox.last_error_code = None
        if tombstone.sla_breached_at is None:
            tombstone.status = "processing"
        ensure_stages(db, deletion_id, now)
        db.commit()
        course_id = tombstone.course_id

    handlers = {
        "tasks": lambda: _cancel_tasks(
            session_factory, course_id, material_queue, exam_queue
        ),
        "objects": lambda: _delete_objects(session_factory, course_id, object_store),
        "vectors": lambda: (vector_repository or VectorRepository()).delete_course(course_id),
        "database": lambda: _delete_database_rows(session_factory, course_id),
    }

    for stage_name, handler in handlers.items():
        with session_factory() as db:
            stage = db.scalar(
                select(DeletionStage).where(
                    DeletionStage.deletion_id == deletion_id,
                    DeletionStage.stage == stage_name,
                )
            )
            if stage is None or stage.status == "complete":
                continue
            stage.status = "processing"
            stage.attempts += 1
            stage.started_at = stage.started_at or now
            stage.updated_at = now
            stage.error_code = None
            db.commit()

        try:
            items_deleted = handler()
        except Exception:  # noqa: BLE001 - adapters raise unrelated provider and database errors
            error_code = {
                "tasks": "task_cancel_failed",
                "objects": "object_store_delete_failed",
                "vectors": "vector_delete_failed",
                "database": "database_purge_failed",
            }[stage_name]
            failed_at = int(clock())
            with session_factory() as db:
                stage = db.scalar(
                    select(DeletionStage).where(
                        DeletionStage.deletion_id == deletion_id,
                        DeletionStage.stage == stage_name,
                    )
                )
                outbox = db.scalar(
                    select(DeletionOutbox).where(DeletionOutbox.deletion_id == deletion_id)
                )
                tombstone = db.get(DeletionTombstone, deletion_id)
                if stage is not None:
                    stage.status = "failed"
                    stage.error_code = error_code
                    stage.updated_at = failed_at
                if outbox is not None:
                    outbox.state = "pending"
                    outbox.updated_at = failed_at
                    outbox.locked_by = None
                    outbox.lock_expires_at = None
                    outbox.last_error_code = error_code
                if tombstone is not None and tombstone.sla_breached_at is None:
                    tombstone.status = "pending"
                db.commit()
            logger.warning(
                "Course deletion stage failed",
                extra={"deletion_id": deletion_id, "stage": stage_name, "error_code": error_code},
            )
            break

        completed_at = int(clock())
        with session_factory() as db:
            stage = db.scalar(
                select(DeletionStage).where(
                    DeletionStage.deletion_id == deletion_id,
                    DeletionStage.stage == stage_name,
                )
            )
            if stage is not None:
                stage.status = "complete"
                stage.items_deleted += int(items_deleted or 0)
                stage.completed_at = completed_at
                stage.error_code = None
                stage.updated_at = completed_at
            db.commit()

    with session_factory() as db:
        stages = list(
            db.scalars(
                select(DeletionStage).where(DeletionStage.deletion_id == deletion_id)
            )
        )
        if stages and all(stage.status == "complete" for stage in stages):
            outbox = db.scalar(
                select(DeletionOutbox).where(DeletionOutbox.deletion_id == deletion_id)
            )
            tombstone = db.get(DeletionTombstone, deletion_id)
            completed_at = int(clock())
            if outbox is not None:
                outbox.state = "complete"
                outbox.updated_at = completed_at
                outbox.locked_by = None
                outbox.lock_expires_at = None
                outbox.last_error_code = None
            if tombstone is not None:
                tombstone.status = "complete"
                tombstone.completed_at = completed_at
            db.commit()
        return deletion_snapshot(db, deletion_id) or {
            "deletion_id": deletion_id,
            "status": "not_found",
            "stages": {},
        }


def _cancel_tasks(session_factory, course_id, material_queue, exam_queue) -> int:
    with session_factory() as db:
        identifiers = TaskRepository(db).cancel_course_jobs(course_id)
    if material_queue is not None:
        for material_id in identifiers["material_ids"]:
            material_queue.clear_dispatch(material_id)
    if exam_queue is not None:
        for job_id in identifiers["exam_job_ids"]:
            exam_queue.clear_dispatch(job_id)
    return len(identifiers["material_ids"]) + len(identifiers["exam_job_ids"])


def _delete_objects(session_factory, course_id: str, object_store) -> int:
    with session_factory() as db:
        return ObjectStoreRepository(db, object_store).delete_course_files(course_id)


def _delete_database_rows(session_factory, course_id: str) -> int:
    with session_factory() as db:
        return TaskRepository(db).delete_course_rows(course_id)
