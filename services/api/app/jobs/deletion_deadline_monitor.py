import logging
from time import time

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.domain.deletion import DeletionTombstone

logger = logging.getLogger(__name__)
WARNING_SECONDS = 23 * 60 * 60


def monitor_deletion_deadlines(session_factory: sessionmaker, clock=time) -> dict[str, int]:
    now = int(clock())
    warned = 0
    breached = 0
    with session_factory() as db:
        pending = list(
            db.scalars(
                select(DeletionTombstone).where(DeletionTombstone.status != "complete")
            )
        )
        for tombstone in pending:
            if tombstone.warned_23h_at is None and now >= tombstone.requested_at + WARNING_SECONDS:
                tombstone.warned_23h_at = now
                warned += 1
                logger.warning(
                    "Course deletion approaching 24h SLA",
                    extra={"deletion_id": tombstone.id, "error_code": "sla_warning_23h"},
                )
            if tombstone.sla_breached_at is None and now >= tombstone.deadline_at:
                tombstone.sla_breached_at = now
                tombstone.status = "overdue"
                breached += 1
                logger.error(
                    "Course deletion exceeded 24h SLA",
                    extra={"deletion_id": tombstone.id, "error_code": "sla_breach_24h"},
                )
        db.commit()
    return {"warned": warned, "breached": breached}
