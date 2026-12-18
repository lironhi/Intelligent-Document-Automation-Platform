"""Content-addressed storage for original documents. Paths never derive from user input."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

from app.core.errors import NotFoundError

_KEY_RE = re.compile(r"^[0-9a-f]{2}/[0-9a-f]{64}\.(pdf|png|jpg)$")


class DocumentStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, content: bytes, sha256: str, extension: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{64}", sha256) or extension not in {"pdf", "png", "jpg"}:
            raise ValueError("invalid storage key components")
        key = f"{sha256[:2]}/{sha256}.{extension}"
        target = self._resolve(key)
        if target.exists():
            return key
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=".upload-")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(content)
            os.replace(tmp_name, target)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        return key

    def _resolve(self, key: str) -> Path:
        if not _KEY_RE.fullmatch(key):
            raise NotFoundError("Document file not found.")
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):  # defence in depth against traversal
            raise NotFoundError("Document file not found.")
        return path

    def read(self, key: str) -> bytes:
        path = self._resolve(key)
        if not path.exists():
            raise NotFoundError("The original document file is no longer available.")
        return path.read_bytes()

    def delete(self, key: str) -> None:
        """Remove a stored file (callers make sure no other document still uses the same content)."""
        self._resolve(key).unlink(missing_ok=True)

    def path_for(self, key: str) -> Path:
        path = self._resolve(key)
        if not path.exists():
            raise NotFoundError("The original document file is no longer available.")
        return path
