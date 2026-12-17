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
from app.core.settings import Settings
from app.domain.material import Material, MaterialParseJob
from app.jobs.material_queue import RedisMaterialQueue
from app.jobs.parse_material import run_material_job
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
            db.scalars(select(MaterialParseJob.material_id).where(MaterialParseJob.status == "queued"))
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
        logger.exception("Material parse job failed before reaching a checkpoint", extra={"material_id": material_id})
        return True
    queue.acknowledge(message_id, material_id)
    return True


def run_worker() -> None:
    settings = Settings()
    engine = create_database_engine(settings.database_url)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    queue = RedisMaterialQueue(settings.redis_url)
    queue.client.ping()
    object_store = S3ObjectStore(settings)
    consumer = f"{socket.gethostname()}-{os.getpid()}"
    queue.ensure_group()
    last_reconcile = 0.0
    logger.info("Material parser worker started", extra={"consumer": consumer})
    try:
        while True:
            if time.monotonic() - last_reconcile >= 15:
                queued = reconcile_jobs(session_factory, queue)
                if queued:
                    logger.info("Reconciled queued material jobs", extra={"count": queued})
                last_reconcile = time.monotonic()
            run_once(session_factory, object_store, queue, consumer)
    finally:
        queue.close()
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--healthcheck", action="store_true")
    options = parser.parse_args()
    if options.healthcheck:
        raise SystemExit(0 if asyncio.run(check_health()) else 1)
    run_worker()
