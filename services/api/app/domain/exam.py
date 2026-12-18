from dataclasses import dataclass, field
from time import time
from uuid import uuid4

from sqlalchemy import JSON, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Exam(Base):
    __tablename__ = "exams"
    __table_args__ = (
        UniqueConstraint("course_id", "generation_key", name="uq_exam_generation_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    blueprint_version_id: Mapped[str] = mapped_column(
        ForeignKey("blueprint_versions.id"), index=True
    )
    focus_version_id: Mapped[str] = mapped_column(ForeignKey("focus_versions.id"), index=True)
    generation_key: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(24), default="published", index=True)
    total_score: Mapped[str] = mapped_column(String(32), default="0")
    question_count: Mapped[int] = mapped_column(Integer, default=0)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[int] = mapped_column(Integer, default=lambda: int(time()))


class ExamBuildJob(Base):
    __tablename__ = "exam_build_jobs"
    __table_args__ = (
        UniqueConstraint("course_id", "generation_key", name="uq_exam_job_generation_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    blueprint_version_id: Mapped[str] = mapped_column(
        ForeignKey("blueprint_versions.id"), index=True
    )
    focus_version_id: Mapped[str] = mapped_column(ForeignKey("focus_versions.id"), index=True)
    generation_key: Mapped[str] = mapped_column(String(160))
    material_version_ids: Mapped[list] = mapped_column(JSON, default=list)
    blueprint_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    focus_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(24), default="active", index=True)
    completed_questions: Mapped[int] = mapped_column(Integer, default=0)
    total_questions: Mapped[int] = mapped_column(Integer, default=0)
    retry_counts: Mapped[dict] = mapped_column(JSON, default=dict)
    progress: Mapped[dict] = mapped_column(JSON, default=dict)
    gaps: Mapped[list] = mapped_column(JSON, default=list)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    exam_id: Mapped[str | None] = mapped_column(
        ForeignKey("exams.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[int] = mapped_column(Integer, default=lambda: int(time()))
    updated_at: Mapped[int] = mapped_column(Integer, default=lambda: int(time()))
    locked_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    lock_expires_at: Mapped[int | None] = mapped_column(Integer, nullable=True)


@dataclass(frozen=True)
class ExamProgress:
    job_id: str
    status: str
    completed_questions: int
    total_questions: int
    gaps: list[dict] = field(default_factory=list)
