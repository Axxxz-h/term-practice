from time import time
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.deletion import DELETION_STAGE_NAMES, DeletionStage, DeletionTombstone


def ensure_stages(db: Session, deletion_id: str, now: int | None = None) -> None:
    tombstone = db.get(DeletionTombstone, deletion_id)
    if tombstone is None:
        return
    timestamp = int(time()) if now is None else now
    existing = {
        stage.stage
        for stage in db.scalars(
            select(DeletionStage).where(DeletionStage.deletion_id == deletion_id)
        )
    }
    for stage_name in DELETION_STAGE_NAMES:
        if stage_name not in existing:
            db.add(
                DeletionStage(
                    id=str(uuid4()),
                    deletion_id=deletion_id,
                    stage=stage_name,
                    status="pending",
                    attempts=0,
                    items_deleted=0,
                    updated_at=timestamp,
                )
            )


def deletion_snapshot(db: Session, deletion_id: str) -> dict | None:
    tombstone = db.get(DeletionTombstone, deletion_id)
    if tombstone is None:
        return None
    ensure_stages(db, deletion_id)
    stages = list(
        db.scalars(
            select(DeletionStage)
            .where(DeletionStage.deletion_id == deletion_id)
            .order_by(DeletionStage.id)
        )
    )
    stage_by_name = {row.stage: row for row in stages}
    return {
        "deletion_id": tombstone.id,
        "status": tombstone.status,
        "requested_at": tombstone.requested_at,
        "deadline_at": tombstone.deadline_at,
        "completed_at": tombstone.completed_at,
        "sla_breached": tombstone.sla_breached_at is not None,
        "jobs_cancelled": stage_by_name.get("tasks").items_deleted if "tasks" in stage_by_name else 0,
        "files_deleted": stage_by_name.get("objects").items_deleted if "objects" in stage_by_name else 0,
        "vectors_deleted": stage_by_name.get("vectors").items_deleted if "vectors" in stage_by_name else 0,
        "derived_rows_deleted": stage_by_name.get("database").items_deleted if "database" in stage_by_name else 0,
        "stages": {
            row.stage: {
                "status": row.status,
                "attempts": row.attempts,
                "items_deleted": row.items_deleted,
                "error_code": row.error_code,
                "completed_at": row.completed_at,
            }
            for row in stages
        },
    }
