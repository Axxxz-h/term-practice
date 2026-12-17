from enum import StrEnum
from uuid import uuid4

from sqlalchemy import JSON, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ParserErrorCode(StrEnum):
    EMPTY_PAGE = "empty_page"
    EMPTY_SOURCE = "empty_source"
    INVALID_FILE = "invalid_file"
    PARSE_TIMEOUT = "parse_timeout"
    UNREADABLE_CHART = "unreadable_chart"
    UNREADABLE_FORMULA = "unreadable_formula"
    UNREADABLE_IMAGE = "unreadable_image"
    UNIT_PARSE_FAILED = "unit_parse_failed"


class SourceChunk(Base):
    __tablename__ = "source_chunks"
    __table_args__ = (
        UniqueConstraint("material_id", "unit_key", "chunk_index", name="uq_source_chunk_unit"),
        Index("ix_source_chunks_material_unit", "material_id", "unit_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    material_id: Mapped[str] = mapped_column(
        ForeignKey("materials.id", ondelete="CASCADE"), index=True
    )
    unit_key: Mapped[str] = mapped_column(String(128))
    chunk_index: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), index=True)
    location: Mapped[dict] = mapped_column(JSON)
    error_codes: Mapped[list[str]] = mapped_column(JSON, default=list)
    user_transcription: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[int] = mapped_column(Integer)
