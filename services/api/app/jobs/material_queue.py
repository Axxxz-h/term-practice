"""Compatibility import for the old material queue module.

The portable single-process server uses InProcessMaterialQueue instead of Redis Streams.
"""

from app.jobs.inprocess_queue import InProcessMaterialQueue as RedisMaterialQueue

__all__ = ["RedisMaterialQueue"]