"""Workspace-isolated file storage (P2).

Files live under ``backend/data/files/<file_id>/<safe_name>``. APIs return
``/files/{file_id}`` links; the serving endpoint resolves strictly within this
root, blocking traversal. Metadata is persisted to a JSON index.
"""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path

from app.core.config import BACKEND_DIR

FILE_ROOT = Path(os.getenv("XORE_FILE_ROOT", str(BACKEND_DIR / "data" / "files")))
FILE_ROOT.mkdir(parents=True, exist_ok=True)
INDEX = FILE_ROOT / "_index.json"

_SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_META: dict[str, dict] = {}


def _load_index() -> None:
    global _META
    try:
        import json

        _META = json.loads(INDEX.read_text(encoding="utf-8")) if INDEX.exists() else {}
    except Exception:
        _META = {}


_load_index()


def _save_index() -> None:
    import json

    INDEX.write_text(json.dumps(_META, ensure_ascii=False, indent=2), encoding="utf-8")


def _safe_filename(name: str) -> str:
    base = os.path.basename(name or "file")
    if not _SAFE_NAME.match(base):
        base = "file.bin"
    return base


def put_file(data: bytes, filename: str, mime: str | None = None) -> dict:
    """Store bytes, return metadata incl. the /files/{id} link."""
    file_id = uuid.uuid4().hex[:16]
    folder = FILE_ROOT / file_id
    folder.mkdir(parents=True, exist_ok=True)
    safe = _safe_filename(filename)
    path = folder / safe
    path.write_bytes(data)
    meta = {
        "id": file_id,
        "filename": safe,
        "mime": mime or "application/octet-stream",
        "size": len(data),
        "path": str(path),
        "url": f"/files/{file_id}",
    }
    _META[file_id] = meta
    _save_index()
    return meta


def get_file(file_id: str) -> dict | None:
    if not re.match(r"^[a-f0-9]{16}$", file_id):
        return None  # strict ID shape blocks traversal
    meta = _META.get(file_id)
    if not meta:
        return None
    path = Path(meta["path"])
    # Defense in depth: resolved path must remain under FILE_ROOT.
    try:
        path.resolve().relative_to(FILE_ROOT.resolve())
    except ValueError:
        return None
    if not path.exists():
        return None
    return meta


def list_files() -> list[dict]:
    return [{k: v for k, v in m.items() if k != "path"} for m in _META.values()]
