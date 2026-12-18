from time import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.course import Course
from app.domain.exam import ExamBuildJob
from app.domain.material import Material, MaterialParseJob


class TaskRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def cancel_course_jobs(
        self, course_id: str, *, commit: bool = True
    ) -> dict[str, list[str]]:
        now = int(time())
        material_jobs = list(
            self.db.scalars(
                select(MaterialParseJob)
                .join(Material, Material.id == MaterialParseJob.material_id)
                .where(Material.course_id == course_id)
            )
        )
        exam_jobs = list(
            self.db.scalars(select(ExamBuildJob).where(ExamBuildJob.course_id == course_id))
        )
        material_ids = [job.material_id for job in material_jobs]
        exam_ids = [job.id for job in exam_jobs]
        for job in material_jobs:
            if job.status in {"queued", "processing"}:
                job.status = "canceled"
                job.canceled_at = now
                job.updated_at = now
        for job in exam_jobs:
            if job.status in {"queued", "active"}:
                job.status = "canceled"
                job.locked_by = None
                job.lock_expires_at = None
                job.updated_at = now
        if commit:
            self.db.commit()
        return {"material_ids": material_ids, "exam_job_ids": exam_ids}

    def delete_course_rows(self, course_id: str) -> int:
        """Delete derived rows explicitly so cleanup is reliable with and without FK cascades."""
        from app.domain.attempt import Attempt, AttemptAnswer, AttemptResult
        from app.domain.blueprint import BlueprintVersion
        from app.domain.exam import Exam as ExamRecord
        from app.domain.focus import FocusEvidenceSnapshot, FocusPoint, FocusVersion
        from app.domain.question import QuestionRecord
        from app.domain.review_item import AttemptScore, QuestionReport, ReviewItem
        from app.domain.source_chunk import SourceChunk

        course = self.db.get(Course, course_id)
        if course is None:
            return 0
        material_ids = list(
            self.db.scalars(select(Material.id).where(Material.course_id == course_id))
        )
        focus_ids = list(
            self.db.scalars(select(FocusVersion.id).where(FocusVersion.course_id == course_id))
        )
        exam_ids = list(self.db.scalars(select(ExamRecord.id).where(ExamRecord.course_id == course_id)))
        attempt_ids = list(
            self.db.scalars(select(Attempt.id).where(Attempt.course_id == course_id))
        )
        question_ids = list(
            self.db.scalars(select(QuestionRecord.id).where(QuestionRecord.exam_id.in_(exam_ids)))
        ) if exam_ids else []
        removed = 0

        def delete_rows(model, condition) -> None:
            nonlocal removed
            result = self.db.execute(model.__table__.delete().where(condition))
            removed += max(result.rowcount or 0, 0)

        delete_rows(QuestionReport, QuestionReport.course_id == course_id)
        if attempt_ids:
            delete_rows(ReviewItem, ReviewItem.attempt_id.in_(attempt_ids))
            delete_rows(AttemptScore, AttemptScore.attempt_id.in_(attempt_ids))
            delete_rows(AttemptAnswer, AttemptAnswer.attempt_id.in_(attempt_ids))
            delete_rows(AttemptResult, AttemptResult.attempt_id.in_(attempt_ids))
            delete_rows(Attempt, Attempt.id.in_(attempt_ids))
        delete_rows(ExamBuildJob, ExamBuildJob.course_id == course_id)
        if question_ids:
            delete_rows(QuestionRecord, QuestionRecord.id.in_(question_ids))
        delete_rows(ExamRecord, ExamRecord.course_id == course_id)
        if focus_ids:
            focus_point_ids = list(
                self.db.scalars(select(FocusPoint.id).where(FocusPoint.focus_version_id.in_(focus_ids)))
            )
            if focus_point_ids:
                delete_rows(FocusEvidenceSnapshot, FocusEvidenceSnapshot.focus_point_id.in_(focus_point_ids))
                delete_rows(FocusPoint, FocusPoint.id.in_(focus_point_ids))
            delete_rows(FocusVersion, FocusVersion.id.in_(focus_ids))
        if material_ids:
            delete_rows(SourceChunk, SourceChunk.material_id.in_(material_ids))
            delete_rows(MaterialParseJob, MaterialParseJob.material_id.in_(material_ids))
            delete_rows(Material, Material.id.in_(material_ids))
        delete_rows(BlueprintVersion, BlueprintVersion.course_id == course_id)
        self.db.delete(course)
        removed += 1
        self.db.commit()
        return removed
