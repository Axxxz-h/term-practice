from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import UserPrincipal, get_current_user
from app.domain.blueprint import (
    BlueprintInput,
    BlueprintRowInput,
    RubricCriterionInput,
)
from app.services.blueprint_service import BlueprintService

router = APIRouter(tags=["blueprints"])
NumericInput = StrictInt | StrictFloat


class RubricCriterionPayload(BaseModel):
    name: str = Field(max_length=160)
    points: Decimal | str


class BlueprintRowPayload(BaseModel):
    type_name: str = Field(max_length=80)
    control: str = Field(max_length=48)
    scoring_mode: str = Field(max_length=24)
    question_count: NumericInput
    points_per_question: Decimal | str
    difficulty_percentages: list[NumericInput] = Field(default_factory=lambda: [60, 30, 10])
    is_custom: bool = False
    question_requirement: str = Field(default="", max_length=1000)
    sample_format: str = Field(default="", max_length=2000)
    rubric_criteria: list[RubricCriterionPayload] = Field(default_factory=list)
    numeric_unit: str | None = Field(default=None, max_length=64)
    numeric_tolerance: Decimal | str | None = None


class BlueprintPayload(BaseModel):
    target_score: Decimal | str
    duration_minutes: NumericInput
    rows: list[BlueprintRowPayload] = Field(max_length=50)
    exam_scope: str = Field(default="", max_length=2000)
    timer_enabled: bool = False

    model_config = ConfigDict(extra="forbid")


class BlueprintVersionOutput(BaseModel):
    id: str
    course_id: str
    version: int
    status: str
    payload: dict[str, Any]
    validation: dict[str, Any]
    created_at: int


def _domain_payload(payload: BlueprintPayload) -> BlueprintInput:
    return BlueprintInput(
        target_score=payload.target_score,
        duration_minutes=payload.duration_minutes,
        rows=tuple(
            BlueprintRowInput(
                type_name=row.type_name,
                control=row.control,
                scoring_mode=row.scoring_mode,
                question_count=row.question_count,
                points_per_question=row.points_per_question,
                difficulty_percentages=tuple(row.difficulty_percentages),
                is_custom=row.is_custom,
                question_requirement=row.question_requirement,
                sample_format=row.sample_format,
                rubric_criteria=tuple(
                    RubricCriterionInput(name=criterion.name, points=criterion.points)
                    for criterion in row.rubric_criteria
                ),
                numeric_unit=row.numeric_unit,
                numeric_tolerance=row.numeric_tolerance,
            )
            for row in payload.rows
        ),
        exam_scope=payload.exam_scope,
        timer_enabled=payload.timer_enabled,
    )


@router.get(
    "/api/courses/{course_id}/blueprints/latest",
    response_model=BlueprintVersionOutput | None,
)
def get_latest_blueprint(
    course_id: str,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict | None:
    service = BlueprintService(db)
    if not service.has_owned_course(user.id, course_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Course not found")
    snapshot = service.get_latest(user.id, course_id)
    return snapshot


@router.get(
    "/api/courses/{course_id}/blueprints/{version}",
    response_model=BlueprintVersionOutput,
)
def get_blueprint_version(
    course_id: str,
    version: int,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    snapshot = BlueprintService(db).get_version(user.id, course_id, version)
    if snapshot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Blueprint not found")
    return snapshot


@router.post(
    "/api/courses/{course_id}/blueprints",
    response_model=BlueprintVersionOutput,
    status_code=status.HTTP_201_CREATED,
)
def save_blueprint(
    course_id: str,
    payload: BlueprintPayload,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    snapshot = BlueprintService(db).save(
        user.id,
        course_id,
        _domain_payload(payload),
        payload.model_dump(mode="json"),
    )
    if snapshot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Course not found")
    return snapshot
