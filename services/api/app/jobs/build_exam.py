"""Worker entry point for one durable exam build job."""

from app.services.exam_builder import ExamBuilder


def run_exam_build_job(builder: ExamBuilder, job_id: str, worker_id: str) -> dict:
    """Run a persisted job; the builder owns retry and publish guards."""
    return builder.build(job_id, worker_id=worker_id)
