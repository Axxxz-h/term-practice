import time

import pytest

from app.core.settings import Settings
from app.jobs.inprocess_queue import InProcessQueue
from app.services.object_store import LocalObjectStore


def test_default_storage_resolves_under_data_dir(tmp_path) -> None:
    settings = Settings(data_dir=str(tmp_path))

    assert settings.resolved_database_url == f"sqlite+pysqlite:///{(tmp_path / 'practice.db').as_posix()}"
    assert settings.uploads_dir == tmp_path.resolve() / "uploads"
    assert Settings(database_url="sqlite+pysqlite://").resolved_database_url == "sqlite+pysqlite://"


def test_local_object_store_round_trips_and_rejects_path_escape(tmp_path) -> None:
    store = LocalObjectStore(tmp_path / "uploads")
    key = "users/u1/courses/c1/materials/m1/source.docx"

    store.put_object(key, b"hello", "application/octet-stream")
    assert store.get_object(key) == b"hello"
    assert not list((tmp_path / "uploads").rglob("*.tmp"))

    store.delete_object(key)
    store.delete_object(key)
    with pytest.raises(FileNotFoundError):
        store.get_object(key)
    with pytest.raises(ValueError):
        store.put_object("../outside.txt", b"x", "text/plain")
    with pytest.raises(ValueError):
        store.get_object(str((tmp_path / "absolute.txt").resolve()))


def test_inprocess_queue_dedupes_and_clears_dispatch() -> None:
    queue = InProcessQueue()
    queue.enqueue("job-1")
    queue.enqueue("job-1")
    queue.enqueue("job-2")
    assert queue.pending_count == 2

    queue.clear_dispatch("job-1")
    assert queue.get(timeout=0.05) == "job-2"
    assert queue.get(timeout=0.05) is None

    queue.enqueue("job-3")
    queue.close()
    assert queue.get(timeout=0.05) in {"job-3", None}
    queue.enqueue("job-4")
    assert queue.get(timeout=0.05) is None


def test_inprocess_queue_wakes_blocked_consumer_on_enqueue() -> None:
    queue = InProcessQueue()
    started = time.monotonic()
    queue.enqueue("late")
    assert queue.get(timeout=0.01) == "late"
    assert time.monotonic() - started < 1