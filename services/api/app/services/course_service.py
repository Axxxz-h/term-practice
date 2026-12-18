import time

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.course import Course
from app.domain.deletion import DeletionTombstone
from app.jobs.purge_course import enqueue_course_purge
from app.repos.course_repo import CourseRepository
from app.repos.deletion_repo import DeletionRepository
from app.repos.task_repo import TaskRepository


class CourseService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.courses = CourseRepository(db)
        self.deletions = DeletionRepository(db)

    def create(self, user_id: str, name: str) -> Course:
        clean_name = name.strip()
        if not clean_name or len(clean_name) > 120:
            raise ValueError("Course name must contain 1 to 120 characters")
        course = Course(user_id=user_id, name=clean_name, created_at=int(time.time()))
        self.db.add(course)
        self.db.commit()
        self.db.refresh(course)
        return course

    def list_owned(self, user_id: str) -> list[Course]:
        return self.courses.list_owned(user_id)

    def get_owned(self, user_id: str, course_id: str) -> Course | None:
        return self.courses.get_owned(user_id, course_id)

    def delete(self, user_id: str, course_id: str) -> DeletionTombstone | None:
        tombstone = self.deletions.for_owned_course(user_id, course_id)
        if tombstone is not None:
            return tombstone
        course = self.courses.get_owned(user_id, course_id, include_deleted=True)
        if course is None:
            return None

        now = int(time.time())
        tombstone = DeletionTombstone(
            user_id=user_id,
            course_id=course_id,
            requested_at=now,
            deadline_at=now + 24 * 60 * 60,
            status="pending",
        )
        self.db.add(tombstone)
        TaskRepository(self.db).cancel_course_jobs(course_id, commit=False)
        course.deleted_at = now
        self.db.flush()
        enqueue_course_purge(self.db, tombstone)
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            existing = self.deletions.for_owned_course(user_id, course_id)
            if existing is not None:
                return existing
            raise
        self.db.refresh(tombstone)
        return tombstone
