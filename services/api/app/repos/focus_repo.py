from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.domain.focus import FocusEvidenceSnapshot, FocusPoint, FocusVersion


class FocusRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def next_version(self, course_id: str) -> int:
        latest = self.db.scalar(
            select(FocusVersion.version)
            .where(FocusVersion.course_id == course_id)
            .order_by(desc(FocusVersion.version))
            .limit(1)
        )
        return (latest or 0) + 1

    def points(self, version_id: str) -> list[FocusPoint]:
        return list(
            self.db.scalars(
                select(FocusPoint)
                .where(FocusPoint.focus_version_id == version_id)
                .order_by(FocusPoint.title)
            )
        )

    def evidence_snapshots(self, point_id: str) -> list[FocusEvidenceSnapshot]:
        return list(
            self.db.scalars(
                select(FocusEvidenceSnapshot)
                .where(FocusEvidenceSnapshot.focus_point_id == point_id)
                .order_by(FocusEvidenceSnapshot.source_chunk_id)
            )
        )
