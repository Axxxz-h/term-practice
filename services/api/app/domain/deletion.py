from uuid import uuid4

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

DELETION_STAGE_NAMES = ("tasks", "objects", "vectors", "database")


class DeletionTombstone(Base):
    __tablename__ = "deletion_tombstones"
    __table_args__ = (UniqueConstraint("course_id", name="uq_deletion_course"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    course_id: Mapped[str] = mapped_column(String(36), index=True)
    requested_at: Mapped[int] = mapped_column(Integer)
    completed_at: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deadline_at: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)
    warned_23h_at: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sla_breached_at: Mapped[int | None] = mapped_column(Integer, nullable=True)


class DeletionOutbox(Base):
    __tablename__ = "deletion_outbox"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    deletion_id: Mapped[str] = mapped_column(ForeignKey("deletion_tombstones.id", ondelete="CASCADE"), unique=True)
    state: Mapped[str] = mapped_column(String(24), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[int] = mapped_column(Integer)
    locked_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    lock_expires_at: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)


class DeletionStage(Base):
    __tablename__ = "deletion_stages"
    __table_args__ = (
        UniqueConstraint("deletion_id", "stage", name="uq_deletion_stage_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    deletion_id: Mapped[str] = mapped_column(
        ForeignKey("deletion_tombstones.id", ondelete="CASCADE"), index=True
    )
    stage: Mapped[str] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    items_deleted: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    started_at: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completed_at: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[int] = mapped_column(Integer)
