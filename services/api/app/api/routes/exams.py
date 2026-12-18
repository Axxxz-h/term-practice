from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import UserPrincipal, get_current_user
from app.domain.course import Course
from app.domain.exam import Exam as ExamRecord
from app.domain.exam import ExamBuildJob
from app.domain.question import QuestionRecord
from app.services.exam_builder import ExamBuilder, ExamBuildError

router = APIRouter(tags=["exams"])


class ExamCreatePayload(BaseModel):
    blueprint_version_id: str
    focus_version_id: str
    material_version_ids: list[str] = Field(min_length=1, max_length=20)

    model_config = ConfigDict(extra="forbid")


def _builder(request: Request) -> ExamBuilder:
    return request.app.state.exam_builder


def _raise(error: ExamBuildError) -> None:
    raise HTTPException(status_code=error.status_code, detail=str(error)) from error


@router.post("/api/courses/{course_id}/exams", status_code=status.HTTP_202_ACCEPTED)
def create_exam_job(
    course_id: str,
    payload: ExamCreatePayload,
    request: Request,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict:
    key = (idempotency_key or "").strip()
    if not key or len(key) > 160:
        raise HTTPException(status_code=400, detail="请提供有效的 Idempotency-Key。")
    try:
        job, created = _builder(request).create_job(
            db,
            user.id,
            course_id,
            payload.blueprint_version_id,
            payload.focus_version_id,
            payload.material_version_ids,
            key,
        )
    except ExamBuildError as error:
        _raise(error)
    if created:
        queue = getattr(request.app.state, "exam_queue", None)
        if queue is not None:
            queue.enqueue(job.id)
    return _builder(request)._job_snapshot(job)


@router.get("/api/courses/{course_id}/exam-jobs/{job_id}")
def get_exam_job(
    course_id: str,
    job_id: str,
    request: Request,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    job = db.scalar(
        select(ExamBuildJob).where(
            ExamBuildJob.id == job_id,
            ExamBuildJob.course_id == course_id,
            ExamBuildJob.user_id == user.id,
        ).join(Course, Course.id == ExamBuildJob.course_id).where(Course.deleted_at.is_(None))
    )
    if job is None:
        raise HTTPException(status_code=404, detail="组卷任务不存在。")
    return _builder(request)._job_snapshot(job)


@router.post("/api/courses/{course_id}/exam-jobs/{job_id}/cancel")
def cancel_exam_job(
    course_id: str,
    job_id: str,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    job = db.scalar(
        select(ExamBuildJob)
        .join(Course, Course.id == ExamBuildJob.course_id)
        .where(
            ExamBuildJob.id == job_id,
            ExamBuildJob.course_id == course_id,
            ExamBuildJob.user_id == user.id,
            Course.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if job is None:
        raise HTTPException(status_code=404, detail="组卷任务不存在。")
    if job.status in {"completed", "failed", "canceled"}:
        return {
            "id": job.id,
            "status": job.status,
            "completed_questions": job.completed_questions,
            "total_questions": job.total_questions,
            "gaps": job.gaps or [],
            "exam_id": job.exam_id,
        }
    job.status = "canceled"
    job.locked_by = None
    job.lock_expires_at = None
    db.commit()
    return {
        "id": job.id,
        "status": "canceled",
        "completed_questions": job.completed_questions,
        "total_questions": job.total_questions,
        "gaps": job.gaps or [],
        "exam_id": None,
    }


@router.get("/api/courses/{course_id}/exams/latest")
def get_latest_exam(
    course_id: str,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict | None:
    course = db.scalar(
        select(Course).where(
            Course.id == course_id,
            Course.user_id == user.id,
            Course.deleted_at.is_(None),
        )
    )
    if course is None:
        raise HTTPException(status_code=404, detail="课程不存在。")
    exam = db.scalar(
        select(ExamRecord)
        .where(
            ExamRecord.course_id == course_id,
            ExamRecord.user_id == user.id,
            ExamRecord.status == "published",
        )
        .order_by(ExamRecord.created_at.desc(), ExamRecord.id.desc())
        .limit(1)
    )
    if exam is None:
        return None
    return _exam_payload(db, exam)


@router.get("/api/courses/{course_id}/exams/{exam_id}")
def get_exam(
    course_id: str,
    exam_id: str,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    exam = db.scalar(
        select(ExamRecord)
        .join(Course, Course.id == ExamRecord.course_id)
        .where(
            ExamRecord.id == exam_id,
            ExamRecord.course_id == course_id,
            ExamRecord.user_id == user.id,
            ExamRecord.status == "published",
            Course.deleted_at.is_(None),
        )
    )
    if exam is None:
        raise HTTPException(status_code=404, detail="试卷不存在。")
    return _exam_payload(db, exam)


def _exam_payload(db: Session, exam: ExamRecord) -> dict:
    questions = list(
        db.scalars(
            select(QuestionRecord)
            .where(QuestionRecord.exam_id == exam.id)
            .order_by(QuestionRecord.number)
        )
    )
    return {
        "id": exam.id,
        "course_id": exam.course_id,
        "status": exam.status,
        "simulation": bool((exam.payload or {}).get("simulation")),
        "total_score": exam.total_score,
        "question_count": exam.question_count,
        "blueprint_version_id": exam.blueprint_version_id,
        "focus_version_id": exam.focus_version_id,
        "created_at": exam.created_at,
        "questions": [
            {
                "id": question.id,
                "number": question.number,
                "type_name": question.type_name,
                "control": question.control,
                "scoring_mode": question.scoring_mode,
                "text": question.text,
                "points": question.points,
                "difficulty": question.difficulty,
                "options": question.options,
                "evidence": question.evidence,
            }
            for question in questions
        ],
    }
