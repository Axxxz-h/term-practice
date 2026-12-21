"""In-process durable-job queue used by the single-process portable server.

The database remains the source of truth. Queue contents are only wake-up hints, so losing
them on shutdown is safe: startup reconciliation re-enqueues persisted jobs.
"""

from __future__ import annotations

import threading
import time
from collections import deque


class InProcessQueue:
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._items: deque[str] = deque()
        self._queued: set[str] = set()
        self._closed = False

    def enqueue(self, identifier: str) -> None:
        if not identifier:
            return
        with self._condition:
            if self._closed or identifier in self._queued:
                return
            self._queued.add(identifier)
            self._items.append(identifier)
            self._condition.notify()

    def clear_dispatch(self, identifier: str) -> None:
        with self._condition:
            if identifier not in self._queued:
                return
            self._queued.discard(identifier)
            self._items = deque(item for item in self._items if item != identifier)

    def get(self, timeout: float = 0.5) -> str | None:
        deadline = time.monotonic() + max(timeout, 0)
        with self._condition:
            while not self._items and not self._closed:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._condition.wait(remaining)
            if not self._items:
                return None
            identifier = self._items.popleft()
            self._queued.discard(identifier)
            return identifier

    def close(self) -> None:
        with self._condition:
            self._closed = True
            self._condition.notify_all()

    @property
    def pending_count(self) -> int:
        with self._condition:
            return len(self._items)


class InProcessMaterialQueue(InProcessQueue):
    pass


class InProcessExamQueue(InProcessQueue):
    pass