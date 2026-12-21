"""Compatibility import for the old exam queue module.

The portable single-process server uses InProcessExamQueue instead of Redis Streams.
"""

from app.jobs.inprocess_queue import InProcessExamQueue as RedisExamQueue

__all__ = ["RedisExamQueue"]