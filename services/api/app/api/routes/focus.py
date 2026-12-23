from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import UserPrincipal, get_current_user
from app.services.focus_service import FocusError, FocusService

router = APIRouter(tags=["focus"])


@router.get("/api/courses/{course_id}/recall")
def recall(
    course_id: str, user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict]:
    try:
        return FocusService(db).recall(user.id, course_id)
    except FocusError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


class FocusExtractPayload(BaseModel):
    material_version_ids: list[str] = Field(min_length=1, max_length=20)
    blueprint_version_id: str
    exam_scope: str = Field(default="", max_length=2000)

    model_config = ConfigDict(extra="forbid")


class FocusEditPayload(BaseModel):
    point_id: str
    priority: str | None = None
    reason: str | None = None

    model_config = ConfigDict(extra="forbid")


class FocusConfirmPayload(BaseModel):
    draft_version_id: str
    point_ids: list[str] = Field(min_length=1, max_length=100)
    edits: list[FocusEditPayload] = Field(default_factory=list, max_length=100)

    model_config = ConfigDict(extra="forbid")


class FocusVersionOutput(BaseModel):
    id: str
    course_id: str
    version: int
    status: str
    exam_scope: str
    material_version_ids: list[str]
    gaps: list[dict[str, Any]]
    created_at: int
    points: list[dict[str, Any]]


def _raise(error: FocusError) -> None:
    raise HTTPException(status_code=error.status_code, detail=str(error)) from error


@router.post(
    "/api/courses/{course_id}/focus/extract",
    response_model=FocusVersionOutput,
    status_code=status.HTTP_201_CREATED,
)
def extract_focus(
    course_id: str,
    payload: FocusExtractPayload,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    try:
        return FocusService(db).extract_focus(
            user.id,
            course_id,
            payload.material_version_ids,
            payload.blueprint_version_id,
            payload.exam_scope,
        )
    except FocusError as error:
        _raise(error)


@router.post(
    "/api/courses/{course_id}/focus/confirm",
    response_model=FocusVersionOutput,
    status_code=status.HTTP_201_CREATED,
)
def confirm_focus(
    course_id: str,
    payload: FocusConfirmPayload,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    try:
        return FocusService(db).confirm_focus(
            user.id,
            course_id,
            payload.draft_version_id,
            payload.point_ids,
            [item.model_dump() for item in payload.edits],
        )
    except FocusError as error:
        _raise(error)


@router.get(
    "/api/courses/{course_id}/focus/latest",
    response_model=FocusVersionOutput | None,
)
def get_latest_focus(
    course_id: str,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict | None:
    service = FocusService(db)
    if not service.has_owned_course(user.id, course_id):
        raise HTTPException(status_code=404, detail="课程不存在。")
    return service.get_latest(user.id, course_id)


@router.get("/api/courses/{course_id}/focus/{version}", response_model=FocusVersionOutput)
def get_focus_version(
    course_id: str,
    version: int,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    snapshot = FocusService(db).get_version(user.id, course_id, version)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="重点版本不存在。")
    return snapshot
