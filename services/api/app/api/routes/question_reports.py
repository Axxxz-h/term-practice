from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import UserPrincipal, get_current_user
from app.services.review_service import ReviewError, ReviewService

router = APIRouter(tags=["question-reports"])


class QuestionReportPayload(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)
    exclude_from_attempt_score: bool = False

    model_config = ConfigDict(extra="forbid")


@router.post("/api/attempts/{attempt_id}/questions/{question_id}/report", status_code=201)
def report_question(
    attempt_id: str,
    question_id: str,
    payload: QuestionReportPayload,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    try:
        return ReviewService(db).report_question(
            user.id, attempt_id, question_id, payload.reason, payload.exclude_from_attempt_score
        )
    except ReviewError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
