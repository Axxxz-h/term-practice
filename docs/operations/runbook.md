# Course deletion runbook

Course deletion immediately marks the course unavailable and records a durable purge request in the same database transaction. The worker then processes four resumable stages: cancel active work, delete uploaded objects, remove course vectors, and delete course database rows. A course is reported complete only after all four stages finish.

## Check a deletion

Use the authenticated endpoint `GET /api/deletions/{deletion_id}` as the course owner. The response contains timestamps, overall status, stage status, retry counts, removed item counts, and safe error codes. It does not return course names, filenames, text, answers, or provider error details. A missing or differently owned deletion returns 404.

The web app removes the course immediately after the delete request is accepted and clears that course's local answer drafts. On the next successful course-list sync, it also clears drafts for courses that the server no longer returns, covering a browser that was offline while deletion was requested.

Stage states are `pending`, `processing`, `failed`, and `complete`. Common safe error codes are `task_cancel_failed`, `object_store_delete_failed`, `vector_delete_failed`, and `database_purge_failed`. Logs include the deletion ID, stage, and safe error code so operators can find a failed record without copying course content into logs.

## Retry and recovery

The worker scans the durable outbox every 15 seconds, so a queue dispatch is not required for recovery. A failed stage returns the outbox to `pending`; retry delay grows from one minute to a 15-minute cap, and completed stages are skipped. Object deletion uses idempotent object-store deletes, and the remaining database cleanup is safe to repeat.

Workers hold a five-minute lease while processing a deletion. If a worker stops, the sweeper returns an expired lease to `pending`. Check that the worker is healthy, then use the outbox and stage status to confirm retries are progressing. Do not manually delete the tombstone or outbox row: both are needed for recovery and the student's status page.

The current MVP has no external vector store, so its vector cleanup adapter is an explicit no-op. If a vector backend is added, implement course-scoped vector deletion before relying on this runbook's completion signal.

## 24-hour deadline

At 23 hours, the worker records a warning with the deletion ID and `sla_warning_23h`. At 24 hours, it records `sla_breach_24h`, marks the request overdue, and leaves the purge eligible for retry. The authenticated status endpoint reports `sla_breached: true`. Check worker health, the last incomplete stage, and the corresponding object-store, queue, vector-store, or database dependency; restore the dependency and let the sweeper retry. A later successful purge changes the overall status to `complete` while retaining the breach timestamp for audit.
