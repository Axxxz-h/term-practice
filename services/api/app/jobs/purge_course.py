from sqlalchemy.orm import Session

from app.domain.deletion import DeletionOutbox, DeletionTombstone


def enqueue_course_purge(db: Session, tombstone: DeletionTombstone) -> None:
    """Persist a content-free purge request for the later deletion worker to process."""
    db.add(
        DeletionOutbox(
            deletion_id=tombstone.id,
            state="pending",
            attempts=0,
            created_at=tombstone.requested_at,
        )
    )
