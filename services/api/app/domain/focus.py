import re
from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import JSON, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class FocusReason(StrEnum):
    EXAM_SCOPE_EXPLICIT = "exam_scope_explicit"
    TEACHER_EXPLICIT = "teacher_explicit"
    REPEATED_IN_MATERIAL = "repeated_in_material"
    SYSTEM_SUGGESTION = "system_suggestion"


class FocusPriority(StrEnum):
    PRIORITY = "priority"
    NORMAL = "normal"
    SUPPLEMENT = "supplement"
    EXCLUDED = "excluded"


@dataclass(frozen=True)
class EvidenceReference:
    id: str
    unit_key: str
    material_name: str
    location: dict
    text: str


@dataclass(frozen=True)
class FocusPointDraft:
    id: str
    title: str
    chapter: str
    explanation: str
    applicable_question_types: tuple[str, ...]
    priority: FocusPriority
    reason: FocusReason
    evidence_ids: tuple[str, ...]
    confirmation_status: str = "pending"
    teacher_confirmation: bool = False
    validation_errors: tuple[str, ...] = field(default_factory=tuple)


class FocusVersion(Base):
    __tablename__ = "focus_versions"
    __table_args__ = (
        UniqueConstraint("course_id", "version", name="uq_focus_course_version"),
        Index("ix_focus_versions_course_status", "course_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    blueprint_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("blueprint_versions.id", ondelete="SET NULL"), nullable=True
    )
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24), index=True)
    exam_scope: Mapped[str] = mapped_column(Text, default="")
    material_version_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    gaps: Mapped[list[dict]] = mapped_column(JSON, default=list)
    created_at: Mapped[int] = mapped_column(Integer)


class FocusPoint(Base):
    __tablename__ = "focus_points"
    __table_args__ = (
        Index("ix_focus_points_version_status", "focus_version_id", "confirmation_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    focus_version_id: Mapped[str] = mapped_column(
        ForeignKey("focus_versions.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(240))
    chapter: Mapped[str] = mapped_column(String(240), default="")
    explanation: Mapped[str] = mapped_column(Text)
    applicable_question_types: Mapped[list[str]] = mapped_column(JSON, default=list)
    priority: Mapped[str] = mapped_column(String(24), default=FocusPriority.NORMAL.value)
    reason: Mapped[str] = mapped_column(String(32), default=FocusReason.SYSTEM_SUGGESTION.value)
    evidence_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    confirmation_status: Mapped[str] = mapped_column(String(24), default="pending")
    teacher_confirmation: Mapped[bool] = mapped_column(default=False)
    validation_errors: Mapped[list[str]] = mapped_column(JSON, default=list)


class FocusEvidenceSnapshot(Base):
    __tablename__ = "focus_evidence_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "focus_point_id", "source_chunk_id", name="uq_focus_evidence_point_source"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    focus_point_id: Mapped[str] = mapped_column(
        ForeignKey("focus_points.id", ondelete="CASCADE"), index=True
    )
    source_chunk_id: Mapped[str] = mapped_column(
        ForeignKey("source_chunks.id", ondelete="CASCADE"), index=True
    )
    material_name: Mapped[str] = mapped_column(String(255))
    unit_key: Mapped[str] = mapped_column(String(128))
    location: Mapped[dict] = mapped_column(JSON)
    text: Mapped[str] = mapped_column(Text)


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _normalized_text(value: str) -> str:
    return re.sub(r"[^\w]+", "", value.casefold(), flags=re.UNICODE)


def _explanation_supported(explanation: str, evidence: EvidenceReference) -> bool:
    statement = _normalized_text(explanation)
    source = _normalized_text(evidence.text)
    if not statement or not source:
        return False
    if statement in source:
        return True
    if len(statement) < 8:
        return False
    statement_bigrams = {statement[index : index + 2] for index in range(len(statement) - 1)}
    source_bigrams = {source[index : index + 2] for index in range(len(source) - 1)}
    return bool(statement_bigrams) and (
        len(statement_bigrams & source_bigrams) / len(statement_bigrams) >= 0.72
    )


def parse_focus_candidates(
    candidates: list[dict], evidence_by_id: dict[str, EvidenceReference]
) -> list[FocusPointDraft]:
    if not isinstance(candidates, list):
        raise TypeError("Focus candidates must be an array")
    if len(candidates) > 100:
        raise ValueError("Focus output contains too many candidates")
    points: list[FocusPointDraft] = []
    for candidate in candidates:
        schema_valid = isinstance(candidate, dict)
        if not isinstance(candidate, dict):
            candidate = {}
        title = _text(candidate.get("title"))
        chapter = _text(candidate.get("chapter"))
        explanation = _text(candidate.get("explanation"))
        types = candidate.get("applicable_question_types")
        question_types = (
            tuple(_text(item) for item in types if _text(item)) if isinstance(types, list) else ()
        )
        errors: list[str] = []
        if not schema_valid or set(candidate) - {
            "title",
            "chapter",
            "explanation",
            "applicable_question_types",
            "evidence_ids",
        }:
            errors.append("schema_invalid")
        if not title:
            errors.append("title_required")
        if not chapter:
            errors.append("chapter_required")
        if not explanation:
            errors.append("explanation_required")
        if (
            not isinstance(types, list)
            or any(not isinstance(item, str) or not item.strip() for item in types)
            or len(types) > 20
        ):
            errors.append("schema_invalid")
        raw_ids = candidate.get("evidence_ids")
        if not isinstance(raw_ids, list) or any(not isinstance(item, str) for item in raw_ids):
            errors.append("schema_invalid")
            raw_ids = []
        ids = list(dict.fromkeys(raw_ids))
        if len(ids) > 30:
            errors.append("schema_invalid")
            ids = ids[:30]
        parseable_ids = []
        for evidence_id in ids:
            try:
                UUID(evidence_id)
            except ValueError:
                errors.append("malformed_evidence_id")
                continue
            if evidence_id in evidence_by_id:
                parseable_ids.append(evidence_id)
        evidence_ids = tuple(parseable_ids)
        if len(title) > 240 or len(chapter) > 240 or len(explanation) > 8000:
            errors.append("schema_invalid")
        if not evidence_ids:
            errors.append("evidence_required")
        if evidence_ids and not any(
            _explanation_supported(explanation, evidence_by_id[item]) for item in evidence_ids
        ):
            errors.append("explanation_not_supported")
        repeated_evidence = [
            evidence_by_id[item]
            for item in evidence_ids
            if title.casefold() in evidence_by_id[item].text.casefold()
            and _explanation_supported(explanation, evidence_by_id[item])
        ]
        distinct_locations = {
            (item.material_name, item.unit_key, repr(sorted(item.location.items())))
            for item in repeated_evidence
        }
        if not errors and len(distinct_locations) >= 2:
            reason = FocusReason.REPEATED_IN_MATERIAL
        else:
            reason = FocusReason.SYSTEM_SUGGESTION
        points.append(
            FocusPointDraft(
                id=str(uuid4()),
                title=title,
                chapter=chapter,
                explanation=explanation,
                applicable_question_types=question_types,
                priority=FocusPriority.NORMAL,
                reason=reason,
                evidence_ids=evidence_ids,
                teacher_confirmation=False,
                validation_errors=tuple(errors),
            )
        )
    return points
