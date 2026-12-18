from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.domain.review_item import QuestionReport


class QuestionReportRepository:
    def __init__(self, session_factory: sessionmaker) -> None:
        self.session_factory = session_factory

    def is_blocked(self, question_fingerprint: str, course_id: str) -> bool:
        db: Session = self.session_factory()
        try:
            return (
                db.scalar(
                    select(QuestionReport.id).where(
                        QuestionReport.question_fingerprint == question_fingerprint,
                        QuestionReport.course_id == course_id,
                        QuestionReport.status == "active",
                    )
                )
                is not None
            )
        finally:
            db.close()
