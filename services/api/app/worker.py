"""In-process background worker for the single-process portable server.

Replaces the old Redis Streams worker process. Persisted database jobs remain the source of
truth; in-memory queues only wake worker threads, and startup reconciliation recovers jobs left
behind by a previous shutdown.
"""

from __future__ import annotations

import logging
import os
import socket
import threading
import time

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.domain.exam import ExamBuildJob
from app.domain.material import Material, MaterialParseJob
from app.jobs.build_exam import run_exam_build_job
from app.jobs.deletion_deadline_monitor import monitor_deletion_deadlines
from app.jobs.deletion_sweeper import run_next_deletion, sweep_deletions
from app.jobs.inprocess_queue import InProcessExamQueue, InProcessMaterialQueue
from app.jobs.parse_material import run_material_job
from app.services.exam_builder import ExamBuilder

logger = logging.getLogger(__name__)
STALE_JOB_SECONDS = 900


def reconcile_jobs(
    session_factory: sessionmaker,
    queue: InProcessMaterialQueue,
    *,
    force_reset_processing: bool = False,
) -> int:
    now = int(time.time())
    with session_factory() as db:
        query = select(MaterialParseJob).where(MaterialParseJob.status == "processing")
        if not force_reset_processing:
            query = query.where(MaterialParseJob.updated_at < now - STALE_JOB_SECONDS)
        stale = list(db.scalars(query))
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


def reconcile_exam_jobs(
    session_factory: sessionmaker,
    queue: InProcessExamQueue,
    *,
    force_reset_active: bool = False,
) -> int:
    """Requeue durable exam jobs after a worker restart or lease expiry."""
    now = int(time.time())
    queued_ids: set[str] = set()
    with session_factory() as db:
        query = select(ExamBuildJob).where(ExamBuildJob.status == "active")
        if not force_reset_active:
            query = query.where(
                ExamBuildJob.lock_expires_at.is_not(None),
                ExamBuildJob.lock_expires_at < now,
            )
        stale = list(db.scalars(query))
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


class LocalBackgroundWorker:
    """Runs material parsing, exam building and deletion cleanup inside the API process."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker,
        object_store,
        material_queue: InProcessMaterialQueue,
        exam_queue: InProcessExamQueue,
        exam_builder: ExamBuilder,
        settings,
    ) -> None:
        self.session_factory = session_factory
        self.object_store = object_store
        self.material_queue = material_queue
        self.exam_queue = exam_queue
        self.exam_builder = exam_builder
        self.settings = settings
        self.consumer = f"local-{socket.gethostname()}-{os.getpid()}"
        self.stop_event = threading.Event()
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        try:
            materials = reconcile_jobs(
                self.session_factory, self.material_queue, force_reset_processing=True
            )
            exams = reconcile_exam_jobs(
                self.session_factory, self.exam_queue, force_reset_active=True
            )
            sweep_deletions(self.session_factory)
            if materials or exams:
                logger.info(
                    "Recovered durable jobs on startup",
                    extra={"material_jobs": materials, "exam_jobs": exams},
                )
        except Exception:
            logger.exception("Startup job reconciliation failed; background loops will retry")

        specs = (
            ("material-worker", self._material_loop),
            ("exam-worker", self._exam_loop),
            ("maintenance-worker", self._maintenance_loop),
        )
        for name, target in specs:
            thread = threading.Thread(target=target, name=name, daemon=True)
            thread.start()
            self._threads.append(thread)
        logger.info("Local background worker started", extra={"consumer": self.consumer})

    def stop(self) -> None:
        self.stop_event.set()
        self.material_queue.close()
        self.exam_queue.close()
        for thread in self._threads:
            thread.join(timeout=5)
        self._threads.clear()

    def _material_loop(self) -> None:
        while not self.stop_event.is_set():
            material_id = self.material_queue.get(timeout=0.5)
            if material_id is None:
                continue
            try:
                run_material_job(
                    self.session_factory,
                    self.object_store,
                    material_id,
                    timeout_seconds=self.settings.material_parse_timeout_seconds,
                )
            except Exception:
                logger.exception(
                    "Material parse job failed before reaching a checkpoint",
                    extra={"material_id": material_id},
                )

    def _exam_loop(self) -> None:
        while not self.stop_event.is_set():
            job_id = self.exam_queue.get(timeout=0.5)
            if job_id is None:
                continue
            try:
                run_exam_build_job(self.exam_builder, job_id, self.consumer)
            except Exception:
                logger.exception(
                    "Exam build job failed before reaching a checkpoint",
                    extra={"job_id": job_id},
                )

    def _maintenance_loop(self) -> None:
        last_reconcile = 0.0
        last_deadline_check = 0.0
        while not self.stop_event.is_set():
            now = time.monotonic()
            if now - last_reconcile >= 5:
                for label, action in (
                    ("material reconciliation", lambda: reconcile_jobs(
                        self.session_factory, self.material_queue
                    )),
                    ("exam reconciliation", lambda: reconcile_exam_jobs(
                        self.session_factory, self.exam_queue
                    )),
                    ("deletion sweep", lambda: sweep_deletions(self.session_factory)),
                ):
                    try:
                        action()
                    except Exception:
                        logger.exception("Background %s failed", label)
                last_reconcile = now
            if now - last_deadline_check >= 60:
                try:
                    monitor_deletion_deadlines(self.session_factory)
                except Exception:
                    logger.exception("Deletion deadline monitor failed")
                last_deadline_check = now

            worked = False
            try:
                worked = run_next_deletion(
                    self.session_factory,
                    self.object_store,
                    self.material_queue,
                    self.exam_queue,
                    worker_id=self.consumer,
                )
            except Exception:
                logger.exception("Course deletion worker failed")
            if not worked:
                self.stop_event.wait(1.0)


def main() -> None:
    from app.local_server import main as run_local_server

    run_local_server()


if __name__ == "__main__":
    main()