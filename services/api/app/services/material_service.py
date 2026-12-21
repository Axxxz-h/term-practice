import hashlib
import logging
import mimetypes
import unicodedata
from pathlib import PurePosixPath
from time import time
from uuid import uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.settings import current_model_processing_notice_version
from app.domain.course import Course
from app.domain.material import Material, MaterialParseJob
from app.domain.source_chunk import SourceChunk

logger = logging.getLogger(__name__)
SUPPORTED_FORMATS = {
    ".pdf": "pdf",
    ".pptx": "pptx",
    ".docx": "docx",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
}
CONTENT_TYPES = {
    "pdf": "application/pdf",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class MaterialError(ValueError):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


class MaterialService:
    def __init__(self, db: Session, settings, object_store, material_queue) -> None:
        self.db = db
        self.settings = settings
        self.object_store = object_store
        self.material_queue = material_queue

    @staticmethod
    def clean_filename(filename: str) -> tuple[str, str, str]:
        name = PurePosixPath(filename.replace("\\", "/")).name.strip()
        if not name or len(name) > 255 or any(ord(char) < 32 for char in name):
            raise MaterialError(422, "文件名无效。")
        normalized = unicodedata.normalize("NFKC", name).casefold()
        extension = PurePosixPath(name).suffix.casefold()
        file_format = SUPPORTED_FORMATS.get(extension)
        if file_format is None:
            raise MaterialError(
                422,
                "仅支持 PDF、PPTX、DOCX、PNG、JPG、WebP 文件；请先转换旧版 PPT 或 DOC。",
            )
        return name, normalized, file_format

    def require_course(self, user_id: str, course_id: str) -> Course:
        course = self.db.scalar(
            select(Course)
            .where(Course.id == course_id, Course.user_id == user_id, Course.deleted_at.is_(None))
            .with_for_update()
        )
        if course is None:
            raise MaterialError(404, "课程不存在。")
        return course

    def upload(
        self,
        user_id: str,
        course_id: str,
        filename: str,
        content: bytes,
        model_processing_provider_label: str | None = None,
        model_processing_notice_version: str | None = None,
        model_processing_consented_at: int | None = None,
    ) -> Material:
        name, normalized_name, file_format = self.clean_filename(filename)
        size = len(content)
        if size == 0:
            raise MaterialError(422, "文件内容为空。")
        if size > self.settings.material_max_file_bytes:
            raise MaterialError(413, "单个文件不能超过 30 MiB。")

        self.require_course(user_id, course_id)

        retained = list(
            self.db.scalars(
                select(Material).where(Material.course_id == course_id)
            )
        )
        previous = next(
            (item for item in retained if item.normalized_name == normalized_name and item.is_current),
            None,
        )
        current_items = [item for item in retained if item.is_current]
        if previous is None and len(current_items) >= self.settings.course_max_material_count:
            raise MaterialError(
                409,
                f"每门课程最多同时保留 {self.settings.course_max_material_count} 份课件；"
                "上传同名课件会替换旧版本，也可以先移除不再使用的课件。",
            )
        if sum(item.size_bytes for item in retained) + size > self.settings.course_max_material_bytes:
            max_mib = self.settings.course_max_material_bytes // (1024 * 1024)
            raise MaterialError(
                409,
                f"课程保留的材料版本总量不能超过 {max_mib} MiB；请移除不再使用的课件版本后重试。",
            )

        latest_version = self.db.scalar(
            select(func.max(Material.version)).where(
                Material.course_id == course_id,
                Material.normalized_name == normalized_name,
            )
        ) or 0
        content_type = CONTENT_TYPES.get(file_format) or mimetypes.guess_type(name)[0] or "application/octet-stream"
        material_id = str(uuid4())
        object_key = f"users/{user_id}/courses/{course_id}/materials/{material_id}/source.{file_format}"
        now = int(time())
        material = Material(
            id=material_id,
            user_id=user_id,
            course_id=course_id,
            original_name=name,
            normalized_name=normalized_name,
            format=file_format,
            content_type=content_type,
            size_bytes=size,
            sha256=hashlib.sha256(content).hexdigest(),
            object_key=object_key,
            version=latest_version + 1,
            is_current=True,
            status="queued",
            model_processing_provider_label=model_processing_provider_label,
            model_processing_notice_version=model_processing_notice_version,
            model_processing_consented_at=model_processing_consented_at,
            created_at=now,
            updated_at=now,
        )
        job = MaterialParseJob(
            material_id=material_id,
            status="queued",
            attempts=0,
            created_at=now,
            updated_at=now,
        )

        stored = False
        try:
            try:
                self.object_store.put_object(object_key, content, content_type)
                stored = True
            except Exception as error:
                raise MaterialError(503, "材料存储服务暂不可用，请稍后重试。") from error
            if previous is not None:
                previous.is_current = False
            self.db.add_all([material, job])
            self.db.commit()
        except Exception:
            self.db.rollback()
            if stored:
                try:
                    self.object_store.delete_object(object_key)
                except Exception:
                    logger.exception("Could not remove an unreferenced uploaded object")
            raise

        try:
            self.material_queue.enqueue(material_id)
        except Exception:  # noqa: BLE001 - database remains authoritative; worker reconciles
            # The database remains authoritative; startup reconciliation re-enqueues queued jobs.
            logger.warning("Material parse dispatch is pending reconciliation", extra={"material_id": material_id})
        return material

    def get_owned(self, user_id: str, material_id: str) -> Material | None:
        return self.db.scalar(
            select(Material)
            .join(Course, Course.id == Material.course_id)
            .where(
                Material.id == material_id,
                Material.user_id == user_id,
                Course.user_id == user_id,
                Course.deleted_at.is_(None),
            )
        )

    def needs_model_consent(self, material: Material) -> bool:
        if not (
            self.settings.model_provider == "openai-compatible"
            and self.settings.model_data_external
        ):
            return False
        return not (
            material.model_processing_provider_label == self.settings.model_provider_label.strip()
            and material.model_processing_notice_version
            == current_model_processing_notice_version(self.settings)
            and material.model_processing_consented_at is not None
        )

    def reconsent_model_processing(self, user_id: str, material_id: str) -> Material:
        material = self.get_owned(user_id, material_id)
        if material is None:
            raise MaterialError(404, "材料不存在。")
        if not (
            self.settings.model_provider == "openai-compatible"
            and self.settings.model_data_external
        ):
            return material
        now = int(time())
        material.model_processing_provider_label = self.settings.model_provider_label.strip()
        material.model_processing_notice_version = current_model_processing_notice_version(
            self.settings
        )
        material.model_processing_consented_at = now
        material.updated_at = now
        self.db.commit()
        self.db.refresh(material)
        return material

    def list_current(self, user_id: str, course_id: str) -> list[Material]:
        course = self.db.scalar(
            select(Course).where(
                Course.id == course_id,
                Course.user_id == user_id,
                Course.deleted_at.is_(None),
            )
        )
        if course is None:
            raise MaterialError(404, "课程不存在。")
        return list(
            self.db.scalars(
                select(Material)
                .where(Material.course_id == course_id, Material.is_current.is_(True))
                .order_by(Material.created_at.desc(), Material.original_name.asc())
            )
        )

    def coverage(self, material_id: str) -> dict[str, int]:
        material = self.db.get(Material, material_id)
        if material is None:
            return {"total_units": 0, "parsed_units": 0, "needs_confirmation_units": 0, "failed_units": 0, "percent": 0}
        return {
            "total_units": material.total_units,
            "parsed_units": material.parsed_units,
            "needs_confirmation_units": material.needs_confirmation_units,
            "failed_units": material.failed_units,
            "percent": round(material.parsed_units * 100 / material.total_units)
            if material.total_units
            else 0,
        }

    def list_chunks(self, material_id: str, limit: int, offset: int) -> list[SourceChunk]:
        return list(
            self.db.scalars(
                select(SourceChunk)
                .where(SourceChunk.material_id == material_id)
                .order_by(SourceChunk.unit_key, SourceChunk.chunk_index)
                .limit(limit)
                .offset(offset)
            )
        )

    def transcribe(self, user_id: str, material_id: str, chunk_id: str, text: str) -> SourceChunk:
        material = self.get_owned(user_id, material_id)
        if material is None:
            raise MaterialError(404, "材料不存在。")
        transcription = text.strip()
        if not transcription or len(transcription) > 8000:
            raise MaterialError(422, "补充文字需为 1 到 8,000 个 Unicode 字符。")
        chunk = self.db.scalar(
            select(SourceChunk).where(
                SourceChunk.id == chunk_id,
                SourceChunk.material_id == material_id,
            )
        )
        if chunk is None:
            raise MaterialError(404, "出处片段不存在。")
        if chunk.status not in {"needs_confirmation", "failed"}:
            raise MaterialError(409, "该出处片段当前不需要补充确认。")
        unit_key = chunk.unit_key
        for sibling in self.db.scalars(
            select(SourceChunk).where(
                SourceChunk.material_id == material_id,
                SourceChunk.unit_key == unit_key,
            )
        ):
            if sibling.status in {"needs_confirmation", "failed"}:
                sibling.status = "transcribed"
        chunk.user_transcription = transcription

        job = self.db.scalar(
            select(MaterialParseJob).where(MaterialParseJob.material_id == material_id)
        )
        if job is not None and job.status in {"partial", "failed"}:
            rows = self.db.execute(
                select(SourceChunk.unit_key, SourceChunk.status)
                .where(SourceChunk.material_id == material_id)
                .group_by(SourceChunk.unit_key, SourceChunk.status)
            )
            statuses: dict[str, set[str]] = {}
            for key, state in rows:
                statuses.setdefault(key, set()).add(state)
            material.parsed_units = sum(
                1 for values in statuses.values() if values and values <= {"parsed", "transcribed"}
            )
            material.needs_confirmation_units = sum(
                1 for values in statuses.values() if "needs_confirmation" in values
            )
            material.failed_units = sum(1 for values in statuses.values() if "failed" in values)
            if material.failed_units:
                status = "partial" if material.parsed_units or material.needs_confirmation_units else "failed"
            elif material.needs_confirmation_units:
                status = "partial"
            else:
                status = "completed"
            job.status = material.status = status
            if status == "completed":
                job.last_error = None
        now = int(time())
        material.updated_at = now
        if job is not None:
            job.updated_at = now
        self.db.commit()
        return chunk

    def retry(self, user_id: str, material_id: str) -> Material:
        material = self.get_owned(user_id, material_id)
        if material is None:
            raise MaterialError(404, "材料不存在。")
        job = self.db.scalar(
            select(MaterialParseJob).where(MaterialParseJob.material_id == material_id).with_for_update()
        )
        if job is None or job.status not in {"failed", "partial"}:
            raise MaterialError(409, "当前材料没有可重试的解析任务。")
        failed_units = self.db.scalar(
            select(func.count(func.distinct(SourceChunk.unit_key))).where(
                SourceChunk.material_id == material_id,
                SourceChunk.status == "failed",
            )
        ) or 0
        if failed_units == 0 and job.status != "failed":
            raise MaterialError(409, "没有可自动重试的解析位置；需要学生确认或补充内容。")
        now = int(time())
        job.status = material.status = "queued"
        job.last_error = None
        job.updated_at = material.updated_at = now
        self.db.commit()
        try:
            self.material_queue.clear_dispatch(material_id)
            self.material_queue.enqueue(material_id)
        except Exception:  # noqa: BLE001 - database remains authoritative; worker reconciles
            logger.warning("Material retry dispatch is pending reconciliation", extra={"material_id": material_id})
        return material

    def reparse(self, user_id: str, material_id: str) -> Material:
        """Re-run parsing from scratch with the current parser (e.g. after OCR upgrades)."""
        material = self.get_owned(user_id, material_id)
        if material is None:
            raise MaterialError(404, "材料不存在。")
        job = self.db.scalar(
            select(MaterialParseJob).where(MaterialParseJob.material_id == material_id).with_for_update()
        )
        if job is None:
            raise MaterialError(404, "解析任务不存在。")
        if job.status in {"queued", "processing"}:
            raise MaterialError(409, "材料正在解析中，请等待当前解析结束后再重新解析。")
        now = int(time())
        self.db.execute(delete(SourceChunk).where(SourceChunk.material_id == material_id))
        material.total_units = 0
        material.parsed_units = 0
        material.needs_confirmation_units = 0
        material.failed_units = 0
        material.status = "queued"
        material.updated_at = now
        job.status = "queued"
        job.attempts = 0
        job.last_error = None
        job.canceled_at = None
        job.updated_at = now
        self.db.commit()
        try:
            self.material_queue.clear_dispatch(material_id)
            self.material_queue.enqueue(material_id)
        except Exception:  # noqa: BLE001 - database remains authoritative; worker reconciles
            logger.warning(
                "Material reparse dispatch is pending reconciliation",
                extra={"material_id": material_id},
            )
        return material

    def cancel(self, user_id: str, material_id: str) -> Material:
        material = self.get_owned(user_id, material_id)
        if material is None:
            raise MaterialError(404, "材料不存在。")
        job = self.db.scalar(
            select(MaterialParseJob).where(MaterialParseJob.material_id == material_id).with_for_update()
        )
        if job is None:
            raise MaterialError(404, "解析任务不存在。")
        if job.status in {"queued", "processing"}:
            now = int(time())
            job.status = material.status = "canceled"
            job.canceled_at = now
            job.updated_at = material.updated_at = now
            self.db.commit()
        return material

    def remove(self, user_id: str, material_id: str) -> int | None:
        material = self.get_owned(user_id, material_id)
        if material is None:
            raise MaterialError(404, "材料不存在。")
        material_id_value = material.id
        course_id = material.course_id
        normalized_name = material.normalized_name
        version = material.version
        was_current = material.is_current
        object_key = material.object_key
        job = self.db.scalar(
            select(MaterialParseJob).where(MaterialParseJob.material_id == material_id).with_for_update()
        )
        if job is not None and job.status in {"queued", "processing"}:
            now = int(time())
            job.status = material.status = "canceled"
            job.canceled_at = now
            job.updated_at = material.updated_at = now
            self.db.commit()
        try:
            self.object_store.delete_object(object_key)
        except Exception as error:
            self.db.rollback()
            raise MaterialError(503, "材料文件暂时无法移除，请稍后重试。") from error

        previous = None
        if was_current:
            previous = self.db.scalar(
                select(Material)
                .where(
                    Material.course_id == course_id,
                    Material.normalized_name == normalized_name,
                    Material.version < version,
                )
                .order_by(Material.version.desc())
                .limit(1)
                .with_for_update()
            )
        self.db.execute(delete(SourceChunk).where(SourceChunk.material_id == material_id_value))
        if job is not None:
            self.db.delete(job)
        self.db.delete(material)
        if previous is not None:
            previous.is_current = True
        self.db.commit()
        try:
            self.material_queue.clear_dispatch(material_id_value)
        except Exception:  # noqa: BLE001 - stale in-memory dispatch hint is harmless
            logger.warning("Removed material has a stale queue dispatch key", extra={"material_id": material_id_value})
        return previous.version if previous is not None else None
