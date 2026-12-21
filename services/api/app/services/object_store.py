from __future__ import annotations

import os
import tempfile
from pathlib import Path

from app.core.settings import Settings


class LocalObjectStore:
    """Filesystem-backed replacement for S3, rooted under DATA_DIR/uploads."""

    def __init__(self, settings_or_root: Settings | str | Path) -> None:
        if isinstance(settings_or_root, Settings):
            root = settings_or_root.uploads_dir
        else:
            root = Path(settings_or_root)
        self.root = Path(root).expanduser().resolve()

    def _resolve(self, key: str) -> Path:
        candidate = (self.root / key).resolve()
        if not key or Path(key).is_absolute() or not candidate.is_relative_to(self.root):
            raise ValueError("Invalid object key")
        return candidate

    def put_object(self, key: str, body: bytes, content_type: str) -> None:
        del content_type  # Local previews do not depend on S3-style metadata.
        target = self._resolve(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
        )
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(body)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, target)
        except Exception:
            try:
                os.unlink(temporary_name)
            except OSError:
                pass
            raise

    def get_object(self, key: str) -> bytes:
        return self._resolve(key).read_bytes()

    def delete_object(self, key: str) -> None:
        target = self._resolve(key)
        try:
            target.unlink()
        except FileNotFoundError:
            return
        parent = target.parent
        while parent != self.root and parent.is_dir():
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent