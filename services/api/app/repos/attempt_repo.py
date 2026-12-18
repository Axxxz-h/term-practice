from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.attempt import AttemptAnswer, AttemptResult


class AttemptRepository:
    """Small query boundary for answer snapshots and immutable submit results."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def latest_answers(self, attempt_id: str) -> list[AttemptAnswer]:
        rows = list(
            self.db.scalars(
                select(AttemptAnswer)
                .where(AttemptAnswer.attempt_id == attempt_id)
                .order_by(AttemptAnswer.question_id, AttemptAnswer.version.desc())
            )
        )
        latest: dict[str, AttemptAnswer] = {}
        for row in rows:
            latest.setdefault(row.question_id, row)
        return list(latest.values())

    def result(self, attempt_id: str) -> AttemptResult | None:
        return self.db.scalar(select(AttemptResult).where(AttemptResult.attempt_id == attempt_id))
