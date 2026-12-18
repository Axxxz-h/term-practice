from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.exam import ExamBuildJob


class ExamRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_idempotent_job(self, course_id: str, generation_key: str) -> ExamBuildJob | None:
        return self.db.scalar(
            select(ExamBuildJob).where(
                ExamBuildJob.course_id == course_id,
                ExamBuildJob.generation_key == generation_key,
            )
        )

    def create_job(self, job: ExamBuildJob) -> tuple[ExamBuildJob, bool]:
        existing = self.get_idempotent_job(job.course_id, job.generation_key)
        if existing is not None:
            return existing, False
        self.db.add(job)
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            existing = self.get_idempotent_job(job.course_id, job.generation_key)
            if existing is None:
                raise
            return existing, False
        self.db.refresh(job)
        return job, True
