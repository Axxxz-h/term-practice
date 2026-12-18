from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


@dataclass(frozen=True)
class EvidenceChunk:
    id: str
    course_id: str
    material_id: str
    material_version: int
    unit_key: str
    location: dict[str, Any]
    text: str
    status: str = "parsed"

    @property
    def available(self) -> bool:
        return self.status in {"parsed", "transcribed"} and bool(self.text.strip())


@dataclass(frozen=True)
class RubricItem:
    name: str
    points: Decimal


@dataclass(frozen=True)
class QuestionDraft:
    type_name: str
    control: str
    text: str
    points: Decimal
    difficulty: str
    answer: Any
    explanation: str
    focus_id: str | None
    evidence_ids: tuple[str, ...]
    options: tuple[str, ...] = ()
    rubric: tuple[RubricItem, ...] = ()
    answer_evidence_ids: tuple[str, ...] = ()
    explanation_evidence_ids: tuple[str, ...] = ()
    id: str = field(default_factory=lambda: str(uuid4()))

    @classmethod
    def from_json(
        cls, value: dict[str, Any], evidence_ids: set[str] | None = None
    ) -> "QuestionDraft":
        if not isinstance(value, dict):
            raise TypeError("模型响应必须是对象")
        allowed = {
            "type_name",
            "control",
            "text",
            "points",
            "difficulty",
            "answer",
            "explanation",
            "focus_id",
            "evidence_ids",
            "answer_evidence_ids",
            "explanation_evidence_ids",
            "options",
            "rubric",
        }
        if set(value) - allowed:
            raise ValueError("模型响应包含未支持字段")
        raw_ids = value.get("evidence_ids")
        if (
            not isinstance(raw_ids, list)
            or not raw_ids
            or any(not isinstance(item, str) for item in raw_ids)
        ):
            raise ValueError("题目必须引用证据片段")
        ids = tuple(dict.fromkeys(raw_ids))
        if evidence_ids is not None and not set(ids) <= evidence_ids:
            raise ValueError("题目引用了未提供的证据片段")
        answer_ids = value.get("answer_evidence_ids", list(ids))
        explanation_ids = value.get("explanation_evidence_ids", list(ids))
        if (
            not isinstance(answer_ids, list)
            or not answer_ids
            or any(not isinstance(item, str) for item in answer_ids)
            or not isinstance(explanation_ids, list)
            or not explanation_ids
            or any(not isinstance(item, str) for item in explanation_ids)
        ):
            raise ValueError("答案与解析必须分别绑定证据")
        answer_ids = tuple(dict.fromkeys(answer_ids))
        explanation_ids = tuple(dict.fromkeys(explanation_ids))
        if not set(answer_ids + explanation_ids) <= set(ids):
            raise ValueError("答案或解析引用了题目未绑定的证据")
        try:
            points = Decimal(str(value.get("points")))
        except (InvalidOperation, ValueError):
            raise ValueError("题目分值无效") from None
        if not points.is_finite() or points <= 0:
            raise ValueError("题目分值必须为正数")
        options = value.get("options", [])
        if not isinstance(options, list) or any(not isinstance(item, str) for item in options):
            raise ValueError("选项格式无效")
        raw_rubric = value.get("rubric", [])
        if not isinstance(raw_rubric, list):
            raise TypeError("评分量表格式无效")
        rubric: list[RubricItem] = []
        for item in raw_rubric:
            if not isinstance(item, dict) or set(item) != {"name", "points"}:
                raise ValueError("评分量表项格式无效")
            try:
                rubric_points = Decimal(str(item["points"]))
            except (InvalidOperation, ValueError):
                raise ValueError("评分量表分值无效") from None
            rubric.append(RubricItem(str(item["name"]), rubric_points))
        required_text = ("type_name", "control", "text", "difficulty", "explanation")
        if any(
            not isinstance(value.get(key), str) or not value[key].strip() for key in required_text
        ):
            raise ValueError("题目字段不完整")
        return cls(
            type_name=value["type_name"].strip(),
            control=value["control"].strip(),
            text=value["text"].strip(),
            points=points,
            difficulty=value["difficulty"].strip(),
            answer=value.get("answer"),
            explanation=value["explanation"].strip(),
            focus_id=value.get("focus_id") if isinstance(value.get("focus_id"), str) else None,
            evidence_ids=ids,
            options=tuple(options),
            rubric=tuple(rubric),
            answer_evidence_ids=answer_ids,
            explanation_evidence_ids=explanation_ids,
        )


@dataclass(frozen=True)
class ValidationError:
    code: str
    message: str
    question_id: str | None = None


@dataclass
class Question:
    draft: QuestionDraft
    number: int = 0


@dataclass
class Exam:
    course_id: str
    blueprint_version_id: str
    focus_version_id: str
    blueprint_payload: dict[str, Any]
    questions: list[Question]
    id: str = field(default_factory=lambda: str(uuid4()))
    status: str = "draft"
    gap: dict[str, Any] | None = None

    @property
    def total_score(self) -> Decimal:
        return sum((item.draft.points for item in self.questions), start=Decimal(0))


class QuestionRecord(Base):
    __tablename__ = "questions"
    __table_args__ = (UniqueConstraint("exam_id", "number", name="uq_exam_question_number"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    exam_id: Mapped[str] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    type_name: Mapped[str] = mapped_column(String(80))
    control: Mapped[str] = mapped_column(String(48))
    scoring_mode: Mapped[str] = mapped_column(String(24))
    text: Mapped[str] = mapped_column(Text)
    points: Mapped[str] = mapped_column(String(32))
    difficulty: Mapped[str] = mapped_column(String(24))
    answer: Mapped[Any] = mapped_column(JSON)
    options: Mapped[list] = mapped_column(JSON, default=list)
    explanation: Mapped[str] = mapped_column(Text)
    focus_id: Mapped[str] = mapped_column(String(36), index=True)
    rubric: Mapped[list] = mapped_column(JSON, default=list)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
