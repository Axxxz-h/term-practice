import logging
import time
from collections.abc import Callable

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.domain.material import Material, MaterialParseJob
from app.domain.source_chunk import ParserErrorCode, SourceChunk
from app.services.parsers.common import ParsedSourceUnit, chunk_text
from app.services.parsers.docx import parse_docx
from app.services.parsers.image import parse_image
from app.services.parsers.pdf import parse_pdf
from app.services.parsers.pptx import parse_pptx

logger = logging.getLogger(__name__)
Parser = Callable[[bytes], list[ParsedSourceUnit]]
PARSERS: dict[str, Parser] = {
    "pdf": parse_pdf,
    "pptx": parse_pptx,
    "docx": parse_docx,
    "image": parse_image,
}


def _unit_statuses(db: Session, material_id: str) -> dict[str, set[str]]:
    rows = db.execute(
        select(SourceChunk.unit_key, SourceChunk.status)
        .where(SourceChunk.material_id == material_id)
        .group_by(SourceChunk.unit_key, SourceChunk.status)
    )
    statuses: dict[str, set[str]] = {}
    for unit_key, state in rows:
        statuses.setdefault(unit_key, set()).add(state)
    return statuses


def _update_coverage(material: Material, statuses: dict[str, set[str]], total: int) -> None:
    material.total_units = total
    material.parsed_units = sum(
        1 for values in statuses.values() if values and values <= {"parsed", "transcribed"}
    )
    material.needs_confirmation_units = sum(
        1 for values in statuses.values() if "needs_confirmation" in values
    )
    material.failed_units = sum(1 for values in statuses.values() if "failed" in values)


def _save_unit(
    db: Session,
    material: Material,
    job: MaterialParseJob,
    unit: ParsedSourceUnit,
    now: int,
) -> None:
    chunks = chunk_text(unit.text) if unit.text else []
    db.execute(
        delete(SourceChunk).where(
            SourceChunk.material_id == material.id,
            SourceChunk.unit_key == unit.unit_key,
        )
    )
    if not chunks:
        db.add(
            SourceChunk(
                material_id=material.id,
                unit_key=unit.unit_key,
                chunk_index=0,
                text="",
                status=unit.status,
                location=unit.location,
                error_codes=list(unit.error_codes),
                created_at=now,
            )
        )
    else:
        for index, chunk in enumerate(chunks):
            location = dict(unit.location)
            base_start = int(location.get("char_start", 0))
            location["char_start"] = base_start + chunk.char_start
            location["char_end"] = base_start + chunk.char_end
            db.add(
                SourceChunk(
                    material_id=material.id,
                    unit_key=unit.unit_key,
                    chunk_index=index,
                    text=chunk.text,
                    status=unit.status,
                    location=location,
                    error_codes=list(unit.error_codes),
                    created_at=now,
                )
            )
    db.flush()
    _update_coverage(material, _unit_statuses(db, material.id), material.total_units)
    job.updated_at = material.updated_at = now


def _finish(
    session_factory: sessionmaker[Session],
    material_id: str,
    status: str | None = None,
    last_error: str | None = None,
) -> None:
    now = int(time.time())
    with session_factory() as db:
        job = db.scalar(select(MaterialParseJob).where(MaterialParseJob.material_id == material_id))
        material = db.get(Material, material_id)
        if job is None or material is None or job.status == "canceled":
            return
        if status is None:
            statuses = _unit_statuses(db, material_id)
            failed = any("failed" in values for values in statuses.values())
            needs_confirmation = any("needs_confirmation" in values for values in statuses.values())
            successful = any("parsed" in values for values in statuses.values())
            if failed and not successful and not needs_confirmation:
                status = "failed"
            elif failed or needs_confirmation:
                status = "partial"
            else:
                status = "completed"
            if failed:
                last_error = "Some source locations could not be parsed."
        job.status = material.status = status
        job.last_error = last_error
        job.updated_at = material.updated_at = now
        db.commit()


def run_material_job(
    session_factory: sessionmaker[Session],
    object_store,
    material_id: str,
    timeout_seconds: int = 600,
) -> bool:
    """Process a queued material, committing each source unit as a retry checkpoint."""
    started = time.monotonic()
    now = int(time.time())
    with session_factory() as db:
        claimed = db.execute(
            update(MaterialParseJob)
            .where(MaterialParseJob.material_id == material_id, MaterialParseJob.status == "queued")
            .values(status="processing", attempts=MaterialParseJob.attempts + 1, updated_at=now)
        )
        if claimed.rowcount != 1:
            db.rollback()
            return False
        material = db.get(Material, material_id)
        job = db.scalar(select(MaterialParseJob).where(MaterialParseJob.material_id == material_id))
        if material is None or job is None:
            db.rollback()
            return False
        material.status = "processing"
        material.updated_at = now
        object_key, file_format = material.object_key, material.format
        db.commit()

    try:
        content = object_store.get_object(object_key)
    except Exception:
        logger.exception("Could not read a stored material", extra={"material_id": material_id})
        with session_factory() as db:
            material = db.get(Material, material_id)
            job = db.scalar(select(MaterialParseJob).where(MaterialParseJob.material_id == material_id))
            if material is not None and job is not None and job.status == "processing":
                unit = ParsedSourceUnit(
                    unit_key="document",
                    text="",
                    location={"document": True},
                    status="failed",
                    error_codes=(ParserErrorCode.UNIT_PARSE_FAILED.value,),
                )
                _save_unit(db, material, job, unit, int(time.time()))
                db.commit()
        _finish(session_factory, material_id, "failed", "Stored material is temporarily unavailable.")
        return True

    parser = PARSERS.get(file_format)
    units = parser(content) if parser else []
    if not units:
        units = [
            ParsedSourceUnit(
                unit_key="document",
                text="",
                location={"document": True},
                status="failed",
                error_codes=(ParserErrorCode.INVALID_FILE.value,),
            )
        ]

    with session_factory() as db:
        material = db.get(Material, material_id)
        job = db.scalar(select(MaterialParseJob).where(MaterialParseJob.material_id == material_id))
        if material is None or job is None or job.status != "processing":
            return True
        statuses = _unit_statuses(db, material_id)
        _update_coverage(material, statuses, len(units))
        db.commit()

    for index, unit in enumerate(units):
        if time.monotonic() - started >= timeout_seconds:
            with session_factory() as db:
                material = db.get(Material, material_id)
                job = db.scalar(select(MaterialParseJob).where(MaterialParseJob.material_id == material_id))
                if material is None or job is None or job.status != "processing":
                    return True
                for remaining in units[index:]:
                    statuses = _unit_statuses(db, material_id)
                    if remaining.unit_key not in statuses or "failed" in statuses[remaining.unit_key]:
                        timeout_unit = ParsedSourceUnit(
                            unit_key=remaining.unit_key,
                            text="",
                            location=remaining.location,
                            status="failed",
                            error_codes=(ParserErrorCode.PARSE_TIMEOUT.value,),
                        )
                        _save_unit(db, material, job, timeout_unit, int(time.time()))
                db.commit()
            _finish(session_factory, material_id, "partial", "Parsing timed out; retry resumes unfinished locations.")
            return True

        with session_factory() as db:
            job = db.scalar(select(MaterialParseJob).where(MaterialParseJob.material_id == material_id))
            material = db.get(Material, material_id)
            if material is None or job is None or job.status != "processing":
                return True
            prior = _unit_statuses(db, material_id).get(unit.unit_key, set())
            if prior and "failed" not in prior:
                continue
            _save_unit(db, material, job, unit, int(time.time()))
            db.commit()

    _finish(session_factory, material_id)
    return True
