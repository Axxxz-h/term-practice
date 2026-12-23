import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from time import time
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.settings import MODEL_PROCESSING_NOTICE_VERSION
from app.domain.blueprint import BlueprintVersion, allocate_difficulty
from app.domain.course import Course
from app.domain.exam import Exam as ExamRecord
from app.domain.exam import ExamBuildJob
from app.domain.focus import FocusVersion
from app.domain.material import Material
from app.domain.question import EvidenceChunk, Exam, Question, QuestionDraft, QuestionRecord
from app.domain.question_report import EmptyQuestionReportLookup, QuestionReportLookup
from app.domain.source_chunk import SourceChunk
from app.repos.exam_repo import ExamRepository
from app.services.exam_validator import ExamValidator, question_fingerprint
from app.services.focus_service import FocusService, is_boilerplate_text
from app.services.model_provider import ModelProvider, ModelProviderError, call_with_timeout

logger = logging.getLogger(__name__)
MAX_QUESTION_ATTEMPTS = 4  # Initial generation plus three directed retries.
# Bump when prompts, validators, or candidate filtering change so stale partial
# progress from an older failed build is regenerated instead of being reused.
BUILDER_PROGRESS_VERSION = 20
_COURSE_META_PATTERN = re.compile(
    r"(主讲教师|授课教师|任课教师|教师姓名|联系方式|邮箱|e-?mail|@[A-Za-z0-9._%+-]+|"
    r"课程名称|授课时间|上课时间|学分|教材|参考书|考核方式|成绩评定|评分标准|课时安排)",
    re.IGNORECASE,
)
_LEARNING_OBJECTIVE_TITLE = re.compile(
    r"^[\s•·●▪\-*\uf0b7]*(?:理解|掌握|了解|熟悉|学会|能够|重点掌握)"
)
_FOCUS_DEFINITION_SYMBOL = re.compile(
    r"^\s*[•·●▪\-*\uf0b7]*\s*([A-Za-zΑ-ωΩ]+)\s*(?:\([^)]*\))?\s*的?定义"
)
_LEARNING_CONTEXT_PATTERN = re.compile(r"(学习要点|学习目标|学习要求|本章要求|教学目标|课程目标)")


@dataclass(frozen=True)
class _QuestionHistory:
    type_name: str
    control: str
    text: str
    focus_id: str
    answer_key: str = ""
JOB_LEASE_SECONDS = 300
QUESTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": [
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
    ],
    "properties": {
        "type_name": {"type": "string"},
        "control": {"type": "string"},
        "text": {"type": "string"},
        "points": {"type": ["string", "number"]},
        "difficulty": {"type": "string"},
        "answer": {
            "anyOf": [
                {"type": "string"},
                {"type": "number"},
                {"type": "boolean"},
                {"type": "array", "items": {"type": "string"}},
            ]
        },
        "explanation": {"type": "string"},
        "focus_id": {"type": ["string", "null"]},
        "evidence_ids": {"type": "array", "items": {"type": "string"}},
        "answer_evidence_ids": {"type": "array", "items": {"type": "string"}},
        "explanation_evidence_ids": {"type": "array", "items": {"type": "string"}},
        "options": {"type": "array", "items": {"type": "string", "maxLength": 200}},
        "rubric": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["name", "points"],
                "properties": {
                    "name": {"type": "string"},
                    "points": {"type": ["string", "number"]},
                },
                "additionalProperties": False,
            },
        },
    },
    "additionalProperties": False,
    "allOf": [
        {
            "if": {
                "properties": {
                    "control": {"enum": ["single_choice", "multi_select"]}
                }
            },
            "then": {
                "properties": {
                    "options": {
                        "minItems": 4,
                        "maxItems": 4,
                        "uniqueItems": True,
                    }
                }
            },
        }
    ],
}


class ExamBuildError(ValueError):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


class ExamBuilder:
    def __init__(
        self,
        session_factory: sessionmaker,
        model_provider: ModelProvider | Callable[[], ModelProvider],
        report_lookup: QuestionReportLookup | None = None,
        question_timeout_seconds: float = 120,
        model_data_external: bool = False,
        model_provider_label: str = "",
        model_processing_notice_version: str = MODEL_PROCESSING_NOTICE_VERSION,
    ) -> None:
        self.session_factory = session_factory
        self.model_provider = model_provider
        self.report_lookup = report_lookup or EmptyQuestionReportLookup()
        self.question_timeout_seconds = question_timeout_seconds
        self.model_data_external = model_data_external
        self.model_provider_label = model_provider_label.strip()
        self.model_processing_notice_version = model_processing_notice_version

    def _materials_have_current_consent(self, materials: list[Material]) -> bool:
        return all(
            material.model_processing_provider_label == self.model_provider_label
            and material.model_processing_notice_version == self.model_processing_notice_version
            and material.model_processing_consented_at is not None
            for material in materials
        )

    def create_job(
        self,
        db,
        user_id: str,
        course_id: str,
        blueprint_version_id: str,
        focus_version_id: str,
        material_version_ids: list[str],
        generation_key: str,
    ) -> tuple[ExamBuildJob, bool]:
        course = db.scalar(
            select(Course).where(
                Course.id == course_id,
                Course.user_id == user_id,
                Course.deleted_at.is_(None),
            )
        )
        if course is None:
            raise ExamBuildError(404, "课程不存在。")

        existing = ExamRepository(db).get_idempotent_job(course_id, generation_key)
        if existing is not None:
            if (
                existing.blueprint_version_id != blueprint_version_id
                or existing.focus_version_id != focus_version_id
                or existing.material_version_ids != material_version_ids
            ):
                raise ExamBuildError(409, "同一幂等键已用于不同的组卷配置。")
            if self.model_data_external:
                existing_materials = list(
                    db.scalars(
                        select(Material).where(
                            Material.id.in_(existing.material_version_ids),
                            Material.course_id == course_id,
                            Material.user_id == user_id,
                        )
                    )
                )
                if not self._materials_have_current_consent(existing_materials) or len(
                    existing_materials
                ) != len(set(existing.material_version_ids)):
                    raise ExamBuildError(
                        428, "请重新上传材料并确认当前的外部模型处理说明。"
                    )
            return existing, False

        blueprint = db.scalar(
            select(BlueprintVersion).where(
                BlueprintVersion.id == blueprint_version_id,
                BlueprintVersion.course_id == course_id,
                BlueprintVersion.user_id == user_id,
                BlueprintVersion.status == "validated",
            )
        )
        if blueprint is None:
            raise ExamBuildError(404, "已校验的考试蓝图不存在。")
        focus = db.scalar(
            select(FocusVersion).where(
                FocusVersion.id == focus_version_id,
                FocusVersion.course_id == course_id,
                FocusVersion.user_id == user_id,
                FocusVersion.status == "confirmed",
            )
        )
        if focus is None:
            raise ExamBuildError(409, "请先确认当前课程的重点版本。")
        if focus.blueprint_version_id != blueprint.id:
            raise ExamBuildError(409, "重点版本与所选蓝图不匹配，请重新确认重点。")
        confirmed = FocusService(db).require_confirmed_version(user_id, course_id, focus.version)
        requested_ids = list(dict.fromkeys(material_version_ids))
        materials = list(
            db.scalars(
                select(Material).where(
                    Material.id.in_(requested_ids),
                    Material.course_id == course_id,
                    Material.user_id == user_id,
                )
            )
        )
        if len(materials) != len(requested_ids):
            raise ExamBuildError(404, "有材料版本不属于当前课程。")
        if self.model_data_external and not self._materials_have_current_consent(materials):
            raise ExamBuildError(428, "请重新上传材料并确认当前的外部模型处理说明。")
        if not requested_ids or set(requested_ids) != set(confirmed["material_version_ids"]):
            raise ExamBuildError(409, "组卷材料必须与已确认重点使用的材料版本一致。")
        total_questions = sum(
            int(row.get("question_count", 0)) for row in blueprint.payload["rows"]
        )
        previous = self._resumable_progress(
            db, user_id, course_id, blueprint.id, focus.id, requested_ids
        )
        job = ExamBuildJob(
            id=str(uuid4()),
            course_id=course_id,
            user_id=user_id,
            blueprint_version_id=blueprint.id,
            focus_version_id=focus.id,
            generation_key=generation_key,
            material_version_ids=requested_ids,
            blueprint_snapshot=blueprint.payload,
            focus_snapshot=confirmed,
            status="queued",
            total_questions=total_questions,
            completed_questions=len(previous),
            retry_counts={},
            progress={"questions": previous, "builder_version": BUILDER_PROGRESS_VERSION}
            if previous
            else {"builder_version": BUILDER_PROGRESS_VERSION},
            gaps=[],
            created_at=int(time()),
            updated_at=int(time()),
        )
        return ExamRepository(db).create_job(job)

    def _resumable_progress(
        self,
        db,
        user_id: str,
        course_id: str,
        blueprint_version_id: str,
        focus_version_id: str,
        material_version_ids: list[str],
    ) -> dict[str, dict]:
        """Reuse already generated questions from a failed job with the same inputs."""
        candidates = list(
            db.scalars(
                select(ExamBuildJob)
                .where(
                    ExamBuildJob.course_id == course_id,
                    ExamBuildJob.user_id == user_id,
                    ExamBuildJob.blueprint_version_id == blueprint_version_id,
                    ExamBuildJob.focus_version_id == focus_version_id,
                    ExamBuildJob.status == "failed",
                )
                .order_by(ExamBuildJob.created_at.desc())
                .limit(20)
            )
        )
        best: dict[str, dict] = {}
        for candidate in candidates:
            if list(candidate.material_version_ids or []) != material_version_ids:
                continue
            if (candidate.progress or {}).get("builder_version") != BUILDER_PROGRESS_VERSION:
                continue
            questions = dict((candidate.progress or {}).get("questions", {}))
            if len(questions) > len(best):
                best = questions
        return best

    def build(self, job_id: str, worker_id: str = "inline") -> dict:
        claimed = self._claim(job_id, worker_id)
        if claimed is None:
            return self.get_job(job_id) or {"id": job_id, "status": "missing"}
        context = self._load_context(job_id)
        if context is None:
            self._fail(
                job_id,
                worker_id,
                [{"code": "build_context_missing", "message": "组卷快照或课程材料已不可用。"}],
            )
            return self.get_job(job_id) or {"id": job_id, "status": "failed"}
        blueprint = context["blueprint"]
        evidence_by_id: dict[str, EvidenceChunk] = context["evidence"]
        focus_by_id: dict[str, dict] = context["focus_by_id"]
        slots = _make_slots(blueprint)
        for slot in slots:
            candidates = _focus_candidates(slot["row"], focus_by_id, evidence_by_id)
            if not candidates:
                gap = {
                    "code": "insufficient_evidence",
                    "question_number": slot["number"],
                    "question_type": slot["row"].get("type_name"),
                    "message": "该题型没有可用的已确认重点与材料证据，请补充材料或调整蓝图。",
                }
                self._fail(job_id, worker_id, [gap])
                return self.get_job(job_id) or {"id": job_id, "status": "failed", "gaps": [gap]}

        progress = self._job_progress(job_id)
        generated = progress.get("questions", {})
        for slot in slots:
            slot_key = str(slot["number"])
            if slot_key in generated:
                continue
            candidates = _focus_candidates(slot["row"], focus_by_id, evidence_by_id)
            focus_point = candidates[(slot["number"] - 1) % len(candidates)]
            existing_stems = [
                d.get("text", "")
                for d in generated.values()
                if d.get("type_name") == slot["row"].get("type_name") and d.get("text")
            ][-8:]
            row_for_provider = {
                **slot["row"],
                "focus_id": focus_point["id"],
                "difficulty": slot["difficulty"],
                "focus_point": {
                    "title": focus_point.get("title", ""),
                    "chapter": focus_point.get("chapter", ""),
                    "explanation": focus_point.get("explanation", ""),
                },
                "existing_question_stems": existing_stems,
            }
            evidence = [
                evidence_by_id[item]
                for item in focus_point["evidence_ids"]
                if item in evidence_by_id
            ]
            current_history = [
                _QuestionHistory(
                    type_name=str(d.get("type_name", "")),
                    control=str(d.get("control", "")),
                    text=str(d.get("text", "")),
                    focus_id=str(d.get("focus_id") or ""),
                    answer_key=_answer_key(d.get("answer")),
                )
                for d in generated.values()
                if isinstance(d, dict)
            ]
            gap = self._generate_slot(
                job_id,
                worker_id,
                slot,
                row_for_provider,
                focus_point["id"],
                evidence,
                evidence_by_id,
                set(focus_by_id),
                [*context["recent_questions"], *current_history],
                len(slots) > 1,
            )
            if gap is not None:
                self._fail(job_id, worker_id, [gap])
                return self.get_job(job_id) or {"id": job_id, "status": "failed", "gaps": [gap]}
            progress = self._job_progress(job_id)
            generated = progress.get("questions", {})

        questions = [
            Question(_draft_from_json(generated[str(slot["number"])]), number=slot["number"])
            for slot in slots
        ]
        exam = Exam(
            course_id=context["course_id"],
            blueprint_version_id=context["blueprint_version_id"],
            focus_version_id=context["focus_version_id"],
            blueprint_payload=blueprint,
            questions=questions,
        )
        errors = ExamValidator(self.report_lookup).validate(exam, evidence_by_id, set(focus_by_id))
        if errors:
            gaps = [
                {"code": error.code, "message": error.message, "question_id": error.question_id}
                for error in errors
            ]
            self._fail(job_id, worker_id, gaps)
            return self.get_job(job_id) or {"id": job_id, "status": "failed", "gaps": gaps}
        published = self._publish(
            job_id, worker_id, exam, evidence_by_id, blueprint, context["material_version_ids"]
        )
        return published or self.get_job(job_id) or {"id": job_id, "status": "canceled"}

    def _generate_slot(
        self,
        job_id: str,
        worker_id: str,
        slot: dict,
        row: dict,
        focus_id: str,
        evidence: list[EvidenceChunk],
        evidence_by_id: dict[str, EvidenceChunk],
        focus_ids: set[str],
        recent_questions: list[QuestionRecord],
        allow_same_focus_repetition: bool = False,
    ) -> dict | None:
        slot_key = str(slot["number"])
        last_error = "题目未通过结构和出处校验。"
        for _ in range(MAX_QUESTION_ATTEMPTS):
            attempt = self._begin_attempt(job_id, worker_id, slot_key)
            if attempt is None:
                return {"code": "canceled", "message": "组卷已取消。"}
            if attempt > MAX_QUESTION_ATTEMPTS:
                break
            try:
                provider_row = (
                    {**row, "previous_validation_errors": last_error} if attempt > 1 else row
                )
                draft = call_with_timeout(
                    self._provider(),
                    QUESTION_SCHEMA,
                    evidence,
                    provider_row,
                    self.question_timeout_seconds,
                )
            except (ModelProviderError, TimeoutError, ValueError) as error:
                if not self._is_active_owner(job_id, worker_id):
                    return {"code": "canceled", "message": "组卷已取消。"}
                last_error = str(error) or "模型响应无效。"
                continue
            if not self._is_active_owner(job_id, worker_id):
                return {"code": "canceled", "message": "组卷已取消，已丢弃在途模型响应。"}
            if draft.focus_id != focus_id:
                last_error = "生成题目的重点与当前题位不匹配。"
                continue
            topic_error = _focus_topic_mismatch(draft, row)
            if topic_error:
                last_error = topic_error
                continue
            question = Question(draft, number=slot["number"])
            single_exam = Exam(
                course_id=self._job_course_id(job_id),
                blueprint_version_id="",
                focus_version_id="",
                blueprint_payload={"rows": [row]},
                questions=[question],
            )
            errors = ExamValidator(self.report_lookup).validate_question(
                question,
                evidence_by_id,
                focus_ids,
                row,
                single_exam.course_id,
                slot["difficulty"],
            )
            if errors and {error.code for error in errors} == {"explanation_not_supported"}:
                fallback_explanation = _grounded_explanation_fallback(draft, evidence_by_id)
                if fallback_explanation:
                    repaired = replace(draft, explanation=fallback_explanation)
                    repaired_errors = ExamValidator(self.report_lookup).validate_question(
                        Question(repaired, number=slot["number"]),
                        evidence_by_id,
                        focus_ids,
                        row,
                        single_exam.course_id,
                        slot["difficulty"],
                    )
                    if not repaired_errors:
                        draft = repaired
                        errors = []
            duplicate_match = (
                None
                if errors
                else _first_duplicate(
                    draft,
                    recent_questions,
                    allow_same_focus_repetition=allow_same_focus_repetition,
                )
            )
            duplicate = duplicate_match is not None
            if duplicate:
                previous_text = str(getattr(duplicate_match, "text", ""))[:70]
                previous_answer = getattr(duplicate_match, "answer", None)
                previous_answer_text = (
                    "、".join(str(item) for item in previous_answer)
                    if isinstance(previous_answer, list)
                    else str(previous_answer or "")
                )[:70]
                last_error = (
                    f"本题与已有题目实质重复（已有题干：{previous_text}；该题答案："
                    f"{previous_answer_text}）。必须更换考查角度：不要重复该题题干、答案或"
                    "考查事实，改考当前重点中尚未被问到的其他原文要点。"
                )
            elif errors:
                feedback = [error.message for error in errors]
                codes = {error.code for error in errors}
                if "explanation_not_supported" in codes:
                    feedback.append("解析请直接摘录能证明答案的原文原句，避免改写或添加原文没有的限定词")
                if "answer_not_supported" in codes:
                    feedback.append("参考答案或所选选项必须能在所引片段中找到直接依据，请直接摘录原文要点，避免引入片段外内容")
                last_error = "；".join(dict.fromkeys(feedback))
            if errors or duplicate:
                continue
            if not self._save_question(job_id, worker_id, slot_key, draft, slot["number"]):
                return {"code": "canceled", "message": "组卷已取消。"}
            return None
        return {
            "code": "question_generation_failed",
            "question_number": slot["number"],
            "question_type": row.get("type_name"),
            "message": (
                f"第 {slot['number']} 题重试 {MAX_QUESTION_ATTEMPTS - 1} 次后仍不合格：{last_error}"
            ),
        }

    def _provider(self) -> ModelProvider:
        return self.model_provider() if callable(self.model_provider) else self.model_provider

    def _claim(self, job_id: str, worker_id: str) -> bool | None:
        now = int(time())
        with self.session_factory() as db:
            job = db.scalar(select(ExamBuildJob).where(ExamBuildJob.id == job_id).with_for_update())
            if job is None:
                return None
            if job.status in {"completed", "failed", "canceled"}:
                return False
            if (
                job.status == "active"
                and job.lock_expires_at
                and job.lock_expires_at > now
                and job.locked_by != worker_id
            ):
                return False
            job.status = "active"
            job.locked_by = worker_id
            job.lock_expires_at = now + JOB_LEASE_SECONDS
            job.updated_at = now
            db.commit()
        return True

    def _load_context(self, job_id: str) -> dict | None:
        with self.session_factory() as db:
            job = db.get(ExamBuildJob, job_id)
            if job is None or job.status != "active":
                return None
            course = db.scalar(
                select(Course).where(
                    Course.id == job.course_id,
                    Course.user_id == job.user_id,
                    Course.deleted_at.is_(None),
                )
            )
            blueprint_record = db.scalar(
                select(BlueprintVersion).where(
                    BlueprintVersion.id == job.blueprint_version_id,
                    BlueprintVersion.course_id == job.course_id,
                    BlueprintVersion.user_id == job.user_id,
                    BlueprintVersion.status == "validated",
                )
            )
            focus_version = db.scalar(
                select(FocusVersion).where(
                    FocusVersion.id == job.focus_version_id,
                    FocusVersion.course_id == job.course_id,
                    FocusVersion.user_id == job.user_id,
                    FocusVersion.status == "confirmed",
                )
            )
            if course is None or blueprint_record is None or focus_version is None:
                return None
            if self.model_data_external:
                consented_materials = list(
                    db.scalars(
                        select(Material).where(
                            Material.id.in_(job.material_version_ids),
                            Material.course_id == job.course_id,
                            Material.user_id == job.user_id,
                        )
                    )
                )
                if (
                    len(consented_materials) != len(set(job.material_version_ids))
                    or not self._materials_have_current_consent(consented_materials)
                ):
                    return None
            if focus_version.blueprint_version_id != blueprint_record.id:
                return None
            points = job.focus_snapshot.get("points", [])
            source_ids = {
                source.get("id")
                for point in points
                for source in point.get("evidence", [])
                if source.get("id")
            }
            live_sources = db.execute(
                select(SourceChunk, Material)
                .join(Material, Material.id == SourceChunk.material_id)
                .where(
                    SourceChunk.id.in_(source_ids or {"-"}),
                    Material.id.in_(job.material_version_ids),
                    Material.course_id == job.course_id,
                    Material.user_id == job.user_id,
                    SourceChunk.status.in_(["parsed", "transcribed"]),
                )
            ).all()
            live_by_id = {chunk.id: (chunk, material) for chunk, material in live_sources}
            evidence: dict[str, EvidenceChunk] = {}
            focus_by_id: dict[str, dict] = {}
            for point in points:
                if (
                    point.get("confirmation_status") != "confirmed"
                    or point.get("priority") == "excluded"
                ):
                    continue
                evidence_ids: list[str] = []
                for source in point.get("evidence", []):
                    source_id = source.get("id")
                    live = live_by_id.get(source_id)
                    if not source.get("available") or live is None:
                        continue
                    chunk, material = live
                    evidence[source_id] = EvidenceChunk(
                        id=source_id,
                        course_id=job.course_id,
                        material_id=material.id,
                        material_version=material.version,
                        unit_key=source.get("unit_key", chunk.unit_key),
                        location=source.get("location", chunk.location),
                        text=source.get("text", ""),
                        status=chunk.status,
                    )
                    evidence_ids.append(source_id)
                if evidence_ids:
                    focus_by_id[point["id"]] = {**point, "evidence_ids": evidence_ids}
            latest_exam = db.scalar(
                select(ExamRecord)
                .where(ExamRecord.course_id == job.course_id, ExamRecord.status == "published")
                .order_by(ExamRecord.created_at.desc())
                .limit(1)
            )
            recent_questions = (
                list(
                    db.scalars(
                        select(QuestionRecord)
                        .where(QuestionRecord.exam_id == latest_exam.id)
                        .order_by(QuestionRecord.number)
                    )
                )
                if latest_exam
                else []
            )
            return {
                "course_id": course.id,
                "blueprint_version_id": blueprint_record.id,
                "focus_version_id": focus_version.id,
                "blueprint": job.blueprint_snapshot,
                "material_version_ids": list(job.material_version_ids),
                "evidence": evidence,
                "focus_by_id": focus_by_id,
                "recent_questions": recent_questions,
            }

    def _begin_attempt(self, job_id: str, worker_id: str, slot_key: str) -> int | None:
        now = int(time())
        with self.session_factory() as db:
            job = db.scalar(select(ExamBuildJob).where(ExamBuildJob.id == job_id).with_for_update())
            if job is None or job.status != "active" or job.locked_by != worker_id:
                return None
            counts = dict(job.retry_counts or {})
            current = int(counts.get(slot_key, 0))
            if current >= MAX_QUESTION_ATTEMPTS:
                return MAX_QUESTION_ATTEMPTS + 1
            counts[slot_key] = current + 1
            job.retry_counts = counts
            job.updated_at = now
            job.lock_expires_at = now + JOB_LEASE_SECONDS
            db.commit()
            return counts[slot_key]

    def _save_question(
        self, job_id: str, worker_id: str, slot_key: str, draft: QuestionDraft, number: int
    ) -> bool:
        with self.session_factory() as db:
            job = db.scalar(select(ExamBuildJob).where(ExamBuildJob.id == job_id).with_for_update())
            if job is None or job.status != "active" or job.locked_by != worker_id:
                return False
            progress = dict(job.progress or {})
            questions = dict(progress.get("questions", {}))
            questions[slot_key] = {**_draft_json(draft), "number": number}
            progress["questions"] = questions
            job.progress = progress
            job.completed_questions = len(questions)
            job.updated_at = int(time())
            job.lock_expires_at = int(time()) + JOB_LEASE_SECONDS
            db.commit()
            return True

    def _publish(
        self,
        job_id: str,
        worker_id: str,
        exam: Exam,
        evidence_by_id: dict[str, EvidenceChunk],
        blueprint: dict,
        material_version_ids: list[str],
    ) -> dict | None:
        now = int(time())
        with self.session_factory() as db:
            job = db.scalar(select(ExamBuildJob).where(ExamBuildJob.id == job_id).with_for_update())
            if job is None or job.status != "active" or job.locked_by != worker_id:
                return None
            record = ExamRecord(
                id=str(uuid4()),
                course_id=exam.course_id,
                user_id=job.user_id,
                blueprint_version_id=exam.blueprint_version_id,
                focus_version_id=exam.focus_version_id,
                generation_key=job.generation_key,
                status="published",
                total_score=str(exam.total_score),
                question_count=len(exam.questions),
                payload={
                    "simulation": True,
                    "blueprint": blueprint,
                    "material_version_ids": material_version_ids,
                    "focus_version_id": exam.focus_version_id,
                },
                created_at=now,
            )
            db.add(record)
            db.flush()
            rows = {row.get("type_name"): row for row in blueprint.get("rows", [])}
            for question in exam.questions:
                draft = question.draft
                db.add(
                    QuestionRecord(
                        id=draft.id,
                        exam_id=record.id,
                        number=question.number,
                        type_name=draft.type_name,
                        control=draft.control,
                        scoring_mode=rows[draft.type_name].get("scoring_mode", "automatic"),
                        text=draft.text,
                        points=str(draft.points),
                        difficulty=draft.difficulty,
                        answer=draft.answer,
                        options=list(draft.options),
                        explanation=draft.explanation,
                        focus_id=draft.focus_id or "",
                        rubric=[
                            {"name": item.name, "points": str(item.points)} for item in draft.rubric
                        ],
                        evidence=[
                            _evidence_json(evidence_by_id[item]) for item in draft.evidence_ids
                        ],
                        fingerprint=question_fingerprint(draft),
                    )
                )
            job.status = "completed"
            job.exam_id = record.id
            job.locked_by = None
            job.lock_expires_at = None
            job.updated_at = now
            db.commit()
            return self._job_snapshot(job)

    def _fail(self, job_id: str, worker_id: str, gaps: list[dict]) -> None:
        with self.session_factory() as db:
            job = db.scalar(select(ExamBuildJob).where(ExamBuildJob.id == job_id).with_for_update())
            if job is None or job.status != "active" or job.locked_by != worker_id:
                return
            job.status = "failed"
            job.gaps = gaps
            job.last_error = gaps[0].get("message") if gaps else "组卷校验失败。"
            job.locked_by = None
            job.lock_expires_at = None
            job.updated_at = int(time())
            db.commit()

    def _is_active_owner(self, job_id: str, worker_id: str) -> bool:
        with self.session_factory() as db:
            job = db.get(ExamBuildJob, job_id)
            return job is not None and job.status == "active" and job.locked_by == worker_id

    def _job_progress(self, job_id: str) -> dict:
        with self.session_factory() as db:
            job = db.get(ExamBuildJob, job_id)
            return dict(job.progress or {}) if job is not None else {}

    def _job_course_id(self, job_id: str) -> str:
        with self.session_factory() as db:
            job = db.get(ExamBuildJob, job_id)
            return job.course_id if job is not None else ""

    def get_job(self, job_id: str) -> dict | None:
        with self.session_factory() as db:
            job = db.get(ExamBuildJob, job_id)
            return self._job_snapshot(job) if job is not None else None

    @staticmethod
    def _job_snapshot(job: ExamBuildJob) -> dict:
        return {
            "id": job.id,
            "course_id": job.course_id,
            "status": job.status,
            "completed_questions": job.completed_questions,
            "total_questions": job.total_questions,
            "gaps": list(job.gaps or []),
            "exam_id": job.exam_id,
            "updated_at": job.updated_at,
        }


def _make_slots(blueprint: dict) -> list[dict]:
    slots: list[dict] = []
    for row_index, row in enumerate(blueprint.get("rows", [])):
        difficulty_counts = allocate_difficulty(
            int(row["question_count"]), tuple(row.get("difficulty_percentages", [60, 30, 10]))
        )
        levels = [
            name
            for name, count in zip(("基础", "常规", "综合"), difficulty_counts)
            for _ in range(count)
        ]
        for local_index, difficulty in enumerate(levels):
            slots.append(
                {
                    "number": len(slots) + 1,
                    "row_index": row_index,
                    "row": row,
                    "difficulty": difficulty,
                    "local_index": local_index,
                }
            )
    return slots


def _focus_candidates(
    row: dict, focus_by_id: dict[str, dict], evidence_by_id: dict[str, EvidenceChunk]
) -> list[dict]:
    result = []
    for point in focus_by_id.values():
        applicable = point.get("applicable_question_types", [])
        if applicable and row.get("type_name") not in applicable:
            continue
        evidence_ids = [item for item in point.get("evidence_ids", []) if item in evidence_by_id]
        if is_boilerplate_text(str(point.get("title", ""))) and all(
            is_boilerplate_text(evidence_by_id[item].text) for item in evidence_ids
        ):
            continue
        if _is_low_value_focus_point(point, [evidence_by_id[item].text for item in evidence_ids]):
            continue
        if evidence_ids:
            result.append({**point, "evidence_ids": evidence_ids})
    return result


def _is_low_value_focus_point(point: dict, evidence_texts: list[str]) -> bool:
    """Skip cover metadata and learning objectives that make poor exam questions."""
    title = str(point.get("title", "")).strip()
    evidence_text = "\n".join(evidence_texts).strip()
    combined = f"{title}\n{evidence_text}"
    compact = _compact(combined)
    # Cover slides (instructor name, email, course title) carry no examinable knowledge.
    if _COURSE_META_PATTERN.search(combined) and len(compact) <= 200:
        return True
    # "学习要点：理解…… / 掌握……" are study goals, not course facts to quiz on.
    return bool(
        _LEARNING_OBJECTIVE_TITLE.match(title) and _LEARNING_CONTEXT_PATTERN.search(combined)
    )


def _draft_json(draft: QuestionDraft) -> dict:
    return {
        "type_name": draft.type_name,
        "control": draft.control,
        "text": draft.text,
        "points": str(draft.points),
        "difficulty": draft.difficulty,
        "answer": draft.answer,
        "explanation": draft.explanation,
        "focus_id": draft.focus_id,
        "evidence_ids": list(draft.evidence_ids),
        "answer_evidence_ids": list(draft.answer_evidence_ids),
        "explanation_evidence_ids": list(draft.explanation_evidence_ids),
        "options": list(draft.options),
        "rubric": [{"name": item.name, "points": str(item.points)} for item in draft.rubric],
    }


def _draft_from_json(value: dict) -> QuestionDraft:
    # `number` is persisted with the slot progress, while it is not part of
    # the provider's QuestionDraft contract.
    payload = {key: item for key, item in value.items() if key != "number"}
    return QuestionDraft.from_json(payload)


def _evidence_json(evidence: EvidenceChunk) -> dict:
    return {
        "id": evidence.id,
        "material_id": evidence.material_id,
        "material_version": evidence.material_version,
        "unit_key": evidence.unit_key,
        "location": evidence.location,
        "text": evidence.text,
    }


_QUESTION_BOILERPLATE_PHRASES = (
    "根据所给材料",
    "根据课程材料",
    "根据材料中",
    "根据材料",
    "结合材料",
    "阅读材料",
    "根据本章",
    "根据本页",
    "下列哪一项",
    "下列哪项",
    "下列哪些",
    "下列关于",
    "下列",
    "以下",
    "哪一项",
    "哪项",
    "哪些",
    "正确的是",
    "错误的是",
    "不正确的是",
    "正确的",
    "错误",
    "不正确",
    "描述",
    "表述",
    "说法",
    "叙述",
    "关于",
    "有关",
    "请选择",
    "请判断",
    "请简述",
    "请说明",
    "请从",
    "内容",
    "的是",
    "是",
    "的",
)


def _focus_topic_mismatch(draft: QuestionDraft, row: dict) -> str | None:
    """Reject definition questions that silently switched to another symbol in the same chunk."""
    focus_point = row.get("focus_point") or {}
    title = str(focus_point.get("title") or "")
    match = _FOCUS_DEFINITION_SYMBOL.match(title)
    if not match:
        return None
    symbol = match.group(1)
    if len(symbol) > 4:
        return None
    if isinstance(draft.answer, str):
        answer_text = draft.answer
    elif isinstance(draft.answer, list):
        answer_text = " ".join(item for item in draft.answer if isinstance(item, str))
    else:
        answer_text = ""
    haystack = "\n".join([draft.text, draft.explanation, answer_text, *draft.options])
    if re.search(rf"(?<![A-Za-z]){re.escape(symbol)}(?![A-Za-z])", haystack):
        return None
    return f"题目未围绕本重点“{symbol}的定义”出题，请勿换成同一片段中的其他定义或知识点。"


def _bigrams(value: str) -> set[str]:
    return {value[index : index + 2] for index in range(max(len(value) - 1, 0))}


def _grounded_explanation_fallback(draft: QuestionDraft, evidence_by_id: dict) -> str | None:
    """Replace a merely loosely phrased explanation with verbatim cited sentences."""
    source_ids = list(draft.explanation_evidence_ids or draft.answer_evidence_ids)
    units: list[str] = []
    for source_id in source_ids:
        source = evidence_by_id.get(source_id)
        if source is None or not source.available:
            continue
        # Re-join wrapped slide lines inside each bullet block, then split into sentences.
        for block in re.split(r"[\uf0b7•·●▪]", source.text):
            joined = re.sub(r"\s*\n\s*", "", block).strip()
            for sentence in re.split(r"(?<=[。；;！？!?])", joined):
                sentence = sentence.strip()
                if len(_compact(sentence)) >= 4:
                    units.append(sentence)
    if not units:
        return None

    if isinstance(draft.answer, str):
        items = [draft.answer]
    elif isinstance(draft.answer, list):
        items = [item for item in draft.answer if isinstance(item, str)]
    else:
        items = []
    if not items:
        items = [draft.text]

    selected: set[int] = set()
    for item in items:
        item_key = _compact(item)
        if len(item_key) < 2:
            continue
        item_bigrams = _bigrams(item_key)
        best_index: int | None = None
        best_score = 0.0
        for index, unit in enumerate(units):
            unit_key = _compact(unit)
            if not unit_key:
                continue
            if item_key in unit_key or (len(unit_key) >= 6 and unit_key in item_key):
                score = 1000.0 + len(unit_key)
            else:
                overlap = len(item_bigrams & _bigrams(unit_key))
                if overlap == 0:
                    continue
                score = overlap / max(len(item_bigrams), 1)
            if score > best_score:
                best_index = index
                best_score = score
        if best_index is not None and (best_score >= 1000.0 or best_score >= 0.45):
            selected.add(best_index)

    if not selected:
        stem_bigrams = _bigrams(_compact(draft.text))
        best_index = None
        best_score = 0.0
        for index, unit in enumerate(units):
            overlap = len(stem_bigrams & _bigrams(_compact(unit)))
            score = overlap / max(len(stem_bigrams), 1)
            if score > best_score:
                best_index = index
                best_score = score
        if best_index is not None and best_score >= 0.2:
            selected.add(best_index)

    if not selected:
        return None
    chosen: list[str] = []
    length = 0
    for index in sorted(selected):
        unit = units[index]
        if chosen and length + len(unit) > 1200:
            break
        chosen.append(unit)
        length += len(unit)
    return "\n".join(chosen) if chosen else None


def _dedupe_core(value: str) -> str:
    """Keep the topic-specific part of a stem so shared exam templates do not look duplicate."""
    compact = _compact(value)
    for phrase in _QUESTION_BOILERPLATE_PHRASES:
        compact = compact.replace(_compact(phrase), "")
    return compact


def _answer_key(answer: object) -> str:
    if isinstance(answer, str):
        return _compact(answer)
    if isinstance(answer, list):
        keys = sorted(_compact(item) for item in answer if isinstance(item, str) and item.strip())
        return "|".join(key for key in keys if key)
    return ""


def _first_duplicate(
    draft: QuestionDraft,
    questions: list,
    *,
    allow_same_focus_repetition: bool = False,
) -> object | None:
    normalized = _compact(draft.text)
    core = _dedupe_core(draft.text) or normalized
    draft_answer_key = _answer_key(draft.answer)
    draft_focus_id = getattr(draft, "focus_id", None)
    for previous in questions:
        if previous.type_name != draft.type_name or previous.control != draft.control:
            continue
        if (
            allow_same_focus_repetition
            and getattr(previous, "exam_id", None)
            and draft_focus_id
            and getattr(previous, "focus_id", None) == draft_focus_id
        ):
            # Blueprints cycle a small set of focus points across exams. A later
            # exam asking the same canonical question for the same focus is not
            # a duplicate in the harmful sense (repeating a focus point is by
            # design), while duplicates inside one exam remain blocked below.
            continue
        previous_normalized = _compact(previous.text)
        previous_core = _dedupe_core(previous.text) or previous_normalized
        previous_answer_key = getattr(previous, "answer_key", "") or _answer_key(
            getattr(previous, "answer", None)
        )
        if (
            not getattr(previous, "exam_id", None)
            and draft_answer_key
            and len(draft_answer_key) >= 6
            and previous_answer_key
            and len(previous_answer_key) >= 6
            and (
                draft_answer_key == previous_answer_key
                or draft_answer_key in previous_answer_key
                or previous_answer_key in draft_answer_key
                or SequenceMatcher(
                    None, draft_answer_key, previous_answer_key, autojunk=False
                ).ratio()
                >= 0.8
            )
            and (
                core in previous_core
                or previous_core in core
                or SequenceMatcher(None, core, previous_core, autojunk=False).ratio() >= 0.5
                or (
                    len(set(core)) >= 4
                    and len(set(core) & set(previous_core)) / len(set(core) | set(previous_core))
                    >= 0.65
                )
            )
        ):
            return previous
        if (
            min(len(core), len(previous_core)) >= 6
            and (core in previous_core or previous_core in core)
        ):
            return previous
        if (
            min(len(normalized), len(previous_normalized)) >= 8
            and (normalized in previous_normalized or previous_normalized in normalized)
        ):
            return previous
        if SequenceMatcher(None, core, previous_core).ratio() >= 0.86:
            return previous
        if SequenceMatcher(None, normalized, previous_normalized).ratio() >= 0.94:
            return previous
    return None


def _duplicate_of_recent(
    draft: QuestionDraft,
    questions: list,
    *,
    allow_same_focus_repetition: bool = False,
) -> bool:
    return (
        _first_duplicate(
            draft,
            questions,
            allow_same_focus_repetition=allow_same_focus_repetition,
        )
        is not None
    )


def _compact(value: str) -> str:
    return re.sub(r"[^\w]+", "", value.casefold(), flags=re.UNICODE)
