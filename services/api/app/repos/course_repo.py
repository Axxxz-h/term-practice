from sqlalchemy.orm import Session

from app.domain.course import Course


class CourseRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_owned(self, user_id: str) -> list[Course]:
        return (
            self.db.query(Course)
            .filter(Course.user_id == user_id, Course.deleted_at.is_(None))
            .order_by(Course.created_at.desc(), Course.id)
            .all()
        )

    def get_owned(self, user_id: str, course_id: str, include_deleted: bool = False) -> Course | None:
        query = self.db.query(Course).filter(Course.user_id == user_id, Course.id == course_id)
        if not include_deleted:
            query = query.filter(Course.deleted_at.is_(None))
        else:
            query = query.with_for_update()
        return query.first()
