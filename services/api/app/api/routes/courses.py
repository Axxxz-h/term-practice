from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import UserPrincipal, get_current_user
from app.domain.course import Course
from app.services.course_service import CourseService

router = APIRouter(prefix="/api/courses", tags=["courses"])


class CourseInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class CourseOutput(BaseModel):
    id: str
    name: str
    created_at: int

    model_config = ConfigDict(from_attributes=True)


@router.get("", response_model=list[CourseOutput])
def list_courses(
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[Course]:
    return CourseService(db).list_owned(user.id)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=CourseOutput)
def create_course(
    payload: CourseInput,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Course:
    try:
        return CourseService(db).create(user.id, payload.name)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/{course_id}", response_model=CourseOutput)
def get_course(
    course_id: str,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Course:
    course = CourseService(db).get_owned(user.id, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail="Course not found")
    return course


@router.delete("/{course_id}", status_code=status.HTTP_202_ACCEPTED)
def delete_course(
    course_id: str,
    user: Annotated[UserPrincipal, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    tombstone = CourseService(db).delete(user.id, course_id)
    if tombstone is None:
        raise HTTPException(status_code=404, detail="Course not found")
    return {"deletion_id": tombstone.id, "status": "queued"}
