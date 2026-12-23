from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import UserPrincipal, get_current_user
from app.services.review_service import ReviewError, ReviewService

router = APIRouter(tags=["reviews"])


class Mastery(BaseModel):
    mastered: bool


@router.get("/api/courses/{course_id}/review")
def course_review(
    course_id: str, user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict]:
    return ReviewService(db).course_review(user.id, course_id)


@router.post("/api/courses/{course_id}/review/{question_id}")
def mark_review(
    course_id: str, question_id: str, payload: Mastery,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    try:
        return ReviewService(db).mark_review(user.id, course_id, question_id, payload.mastered)
    except ReviewError as error:
        _raise(error)


class ReviewItemPayload(BaseModel):
    question_id: str = Field(min_length=1, max_length=36)
    reason: str = Field(min_length=1, max_length=48)

    model_config = ConfigDict(extra="forbid")


class RubricSelfCheckPayload(BaseModel):
    question_id: str = Field(min_length=1, max_length=36)
    checks: list[bool] = Field(min_length=1, max_length=100)

    model_config = ConfigDict(extra="forbid")


def _raise(error: ReviewError) -> None:
    raise HTTPException(status_code=error.status_code, detail=str(error)) from error


@router.get("/api/attempts/{attempt_id}/result")
def get_result(
    attempt_id: str,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    try:
        return ReviewService(db).result(user.id, attempt_id)
    except ReviewError as error:
        _raise(error)


@router.post("/api/attempts/{attempt_id}/review-items", status_code=201)
def create_review_item(
    attempt_id: str,
    payload: ReviewItemPayload,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    try:
        return ReviewService(db).create_review_item(
            user.id, attempt_id, payload.question_id, payload.reason
        )
    except ReviewError as error:
        _raise(error)


@router.post("/api/attempts/{attempt_id}/self-check", status_code=200)
def self_check(
    attempt_id: str,
    payload: RubricSelfCheckPayload,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    try:
        return ReviewService(db).self_check(
            user.id, attempt_id, payload.question_id, payload.checks
        )
    except ReviewError as error:
        _raise(error)
