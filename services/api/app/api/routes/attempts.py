from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import UserPrincipal, get_current_user
from app.services.attempt_service import AttemptError, AttemptService

router = APIRouter(tags=["attempts"])


class AnswerPayload(BaseModel):
    question_id: str = Field(min_length=1, max_length=36)
    answer: Any

    model_config = ConfigDict(extra="forbid")


def _raise(error: AttemptError) -> None:
    raise HTTPException(status_code=error.status_code, detail=str(error)) from error


@router.post(
    "/api/courses/{course_id}/exams/{exam_id}/attempts", status_code=status.HTTP_201_CREATED
)
def start_attempt(
    course_id: str,
    exam_id: str,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    try:
        return AttemptService(db).start(user.id, course_id, exam_id)
    except AttemptError as error:
        _raise(error)


@router.get("/api/courses/{course_id}/attempts/active")
def get_active_attempt(
    course_id: str,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict | None:
    try:
        return AttemptService(db).active(user.id, course_id)
    except AttemptError as error:
        _raise(error)


@router.get("/api/courses/{course_id}/attempts/latest")
def get_latest_submitted_attempt(
    course_id: str,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict | None:
    try:
        return AttemptService(db).latest_submitted(user.id, course_id)
    except AttemptError as error:
        _raise(error)


@router.get("/api/attempts/{attempt_id}")
def get_attempt(
    attempt_id: str,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    try:
        return AttemptService(db).get(user.id, attempt_id)
    except AttemptError as error:
        _raise(error)


@router.post("/api/attempts/{attempt_id}/answers")
def save_answer(
    attempt_id: str,
    payload: AnswerPayload,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    try:
        return AttemptService(db).save_answer(
            user.id, attempt_id, payload.question_id, payload.answer
        )
    except AttemptError as error:
        _raise(error)


@router.post("/api/attempts/{attempt_id}/submit")
def submit_attempt(
    attempt_id: str,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict:
    try:
        return AttemptService(db).submit(user.id, attempt_id, idempotency_key or "")
    except AttemptError as error:
        _raise(error)
