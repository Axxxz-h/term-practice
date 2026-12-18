"""Redis-backed material parser worker and lightweight dependency probe."""

import argparse
import asyncio
import logging
import os
import socket
import time

from redis.asyncio import Redis as AsyncRedis
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.database import create_database_engine
from app.core.settings import Settings, current_model_processing_notice_version
from app.domain.exam import ExamBuildJob
from app.domain.material import Material, MaterialParseJob
from app.jobs.build_exam import run_exam_build_job
from app.jobs.deletion_deadline_monitor import monitor_deletion_deadlines
from app.jobs.deletion_sweeper import run_next_deletion, sweep_deletions
from app.jobs.exam_queue import RedisExamQueue
from app.jobs.material_queue import RedisMaterialQueue
from app.jobs.parse_material import run_material_job
from app.repos.question_report_repo import QuestionReportRepository
from app.services.exam_builder import ExamBuilder
from app.services.model_provider_factory import create_model_provider
from app.services.object_store import S3ObjectStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger(__name__)
STALE_JOB_SECONDS = 300


async def check_health() -> bool:
    client = AsyncRedis.from_url(Settings().redis_url, socket_connect_timeout=2)
    try:
        return bool(await client.ping())
    finally:
        await client.aclose()


def reconcile_jobs(session_factory: sessionmaker, queue: RedisMaterialQueue) -> int:
    now = int(time.time())
    with session_factory() as db:
        stale = list(
            db.scalars(
                select(MaterialParseJob).where(
                    MaterialParseJob.status == "processing",
                    MaterialParseJob.updated_at < now - STALE_JOB_SECONDS,
                )
            )
        )
        material_ids: set[str] = set()
        for job in stale:
            job.status = "queued"
            job.updated_at = now
            material = db.get(Material, job.material_id)
            if material is not None:
                material.status = "queued"
                material.updated_at = now
            material_ids.add(job.material_id)
        material_ids.update(
            db.scalars(
                select(MaterialParseJob.material_id).where(MaterialParseJob.status == "queued")
            )
        )
        db.commit()
    for material_id in material_ids:
        queue.enqueue(material_id)
    return len(material_ids)


def run_once(
    session_factory: sessionmaker,
    object_store: S3ObjectStore,
    queue: RedisMaterialQueue,
    consumer: str,
    block_ms: int = 1000,
) -> bool:
    message = queue.claim_pending(consumer)
    if not message:
        message = queue.read_own_pending(consumer)
    if not message:
        message = queue.read_one(consumer, block_ms)
    if not message:
        return False
    message_id, fields = message
    material_id = fields.get("material_id")
    if not material_id:
        queue.client.xack(queue.stream, queue.group, message_id)
        return True
    try:
        run_material_job(
            session_factory,
            object_store,
            material_id,
            timeout_seconds=Settings().material_parse_timeout_seconds,
        )
    except Exception:
        logger.exception(
            "Material parse job failed before reaching a checkpoint",
            extra={"material_id": material_id},
        )
        return True
    queue.acknowledge(message_id, material_id)
    return True


def reconcile_exam_jobs(session_factory: sessionmaker, queue: RedisExamQueue) -> int:
    """Requeue durable exam jobs after a worker restart or lease expiry."""
    now = int(time.time())
    queued_ids: set[str] = set()
    with session_factory() as db:
        stale = list(
            db.scalars(
                select(ExamBuildJob).where(
                    ExamBuildJob.status == "active",
                    ExamBuildJob.lock_expires_at.is_not(None),
                    ExamBuildJob.lock_expires_at < now,
                )
            )
        )
        for job in stale:
            job.status = "queued"
            job.locked_by = None
            job.lock_expires_at = None
            job.updated_at = now
            queued_ids.add(job.id)
        queued_ids.update(
            db.scalars(select(ExamBuildJob.id).where(ExamBuildJob.status == "queued"))
        )
        db.commit()
    for job_id in queued_ids:
        queue.enqueue(job_id)
    return len(queued_ids)


def run_exam_once(
    session_factory: sessionmaker,
    queue: RedisExamQueue,
    builder: ExamBuilder,
    consumer: str,
    block_ms: int = 1000,
) -> bool:
    message = queue.claim_pending(consumer)
    if not message:
        message = queue.read_own_pending(consumer)
    if not message:
        message = queue.read_one(consumer, block_ms)
    if not message:
        return False
    message_id, fields = message
    job_id = fields.get("job_id")
    if not job_id:
        queue.client.xack(queue.stream, queue.group, message_id)
        return True
    try:
        run_exam_build_job(builder, job_id, consumer)
    except Exception:
        logger.exception(
            "Exam build job failed before reaching a checkpoint", extra={"job_id": job_id}
        )
        return True
    queue.acknowledge(message_id, job_id)
    return True


def run_worker() -> None:
    settings = Settings()
    settings.validate_for_startup()
    engine = create_database_engine(settings.database_url)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    queue = RedisMaterialQueue(settings.redis_url)
    exam_queue = RedisExamQueue(settings.redis_url)
    queue.client.ping()
    exam_queue.client.ping()
    object_store = S3ObjectStore(settings)
    exam_provider = create_model_provider(settings)
    exam_builder = ExamBuilder(
        session_factory,
        exam_provider,
        report_lookup=QuestionReportRepository(session_factory),
        question_timeout_seconds=settings.model_timeout_seconds,
        model_data_external=(
            settings.model_provider == "openai-compatible" and settings.model_data_external
        ),
        model_provider_label=settings.model_provider_label,
        model_processing_notice_version=current_model_processing_notice_version(settings),
    )
    consumer = f"{socket.gethostname()}-{os.getpid()}"
    queue.ensure_group()
    exam_queue.ensure_group()
    reclaimed_materials = queue.reclaim_pending(consumer)
    reclaimed_exams = exam_queue.reclaim_pending(consumer)
    if reclaimed_materials or reclaimed_exams:
        logger.info(
            "Reclaimed pending jobs from a previous worker",
            extra={"material_jobs": len(reclaimed_materials), "exam_jobs": len(reclaimed_exams)},
        )
    last_reconcile = 0.0
    last_deadline_check = 0.0
    logger.info("Material parser worker started", extra={"consumer": consumer})
    try:
        while True:
            if time.monotonic() - last_reconcile >= 15:
                queued = reconcile_jobs(session_factory, queue)
                if queued:
                    logger.info("Reconciled queued material jobs", extra={"count": queued})
                exam_queued = reconcile_exam_jobs(session_factory, exam_queue)
                if exam_queued:
                    logger.info("Reconciled queued exam jobs", extra={"count": exam_queued})
                deletion_pending = sweep_deletions(session_factory)
                if deletion_pending:
                    logger.info("Reconciled pending course deletions", extra={"count": deletion_pending})
                last_reconcile = time.monotonic()
            if time.monotonic() - last_deadline_check >= 60:
                monitor_deletion_deadlines(session_factory)
                last_deadline_check = time.monotonic()
            run_once(session_factory, object_store, queue, consumer)
            run_exam_once(session_factory, exam_queue, exam_builder, consumer)
            run_next_deletion(session_factory, object_store, queue, exam_queue, worker_id=consumer)
    finally:
        queue.close()
        exam_queue.close()
        close_provider = getattr(exam_provider, "close", None)
        if callable(close_provider):
            close_provider()
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--healthcheck", action="store_true")
    options = parser.parse_args()
    if options.healthcheck:
        raise SystemExit(0 if asyncio.run(check_health()) else 1)
    run_worker()
