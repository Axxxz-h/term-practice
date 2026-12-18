from time import time
from uuid import uuid4

from app.domain.deletion import DeletionOutbox, DeletionTombstone
from app.jobs.deletion_deadline_monitor import monitor_deletion_deadlines
from tests.conftest import register_and_login


def test_deadline_monitor_warns_at_23_hours_and_records_sla_breach(app, client, caplog):
    now = int(time())
    user_id = register_and_login(client, app, "delete-deadline@example.edu")
    session = app.state.session_factory()
    requested_at = now - 23 * 3600 - 1
    tombstone = DeletionTombstone(
        id=str(uuid4()),
        user_id=user_id,
        course_id=str(uuid4()),
        requested_at=requested_at,
        deadline_at=requested_at + 24 * 3600,
        status="pending",
    )
    session.add(tombstone)
    session.flush()
    session.add(
        DeletionOutbox(
            deletion_id=tombstone.id,
            state="pending",
            attempts=0,
            created_at=tombstone.requested_at,
            updated_at=tombstone.requested_at,
        )
    )
    session.commit()
    deletion_id = tombstone.id
    session.close()

    first = monitor_deletion_deadlines(app.state.session_factory, clock=lambda: now)
    assert first == {"warned": 1, "breached": 0}
    second = monitor_deletion_deadlines(app.state.session_factory, clock=lambda: now + 3600)
    assert second == {"warned": 0, "breached": 1}
    assert any(
        getattr(record, "deletion_id", None) == deletion_id for record in caplog.records
    )
    assert "delete-deadline@example.edu" not in caplog.text
    assert "sensitive" not in caplog.text.lower()
    status = client.get(f"/api/deletions/{deletion_id}")
    assert status.status_code == 200
    assert status.json()["status"] == "overdue"
    assert status.json()["sla_breached"] is True
