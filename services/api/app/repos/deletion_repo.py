from sqlalchemy.orm import Session

from app.domain.deletion import DeletionTombstone


class DeletionRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def for_owned_course(self, user_id: str, course_id: str) -> DeletionTombstone | None:
        return (
            self.db.query(DeletionTombstone)
            .filter(DeletionTombstone.user_id == user_id, DeletionTombstone.course_id == course_id)
            .first()
        )
