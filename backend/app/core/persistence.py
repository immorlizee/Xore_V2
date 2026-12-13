"""Lightweight JSON-file persistence for middleware entities (P1+).

Design goals:
- Single source of truth on disk under ``backend/data/*.json``.
- Atomic writes (temp file + os.replace) to avoid corruption on crash.
- Thread-safe (FastAPI sync handlers run in a thread pool).
- No external dependencies — stdlib only, works on Windows/Linux/macOS.

Routers keep reading from ``store._modules`` (the in-memory mirror); this
repository loads that mirror at startup and writes through on every mutation,
so nothing else in the codebase needs to change for persistence.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any, TypeVar

from app.core.config import BACKEND_DIR
from app.schemas.common import utcnow

T = TypeVar("T")

DATA_DIR: Path = Path(os.getenv("XORE_DATA_DIR", str(BACKEND_DIR / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _atomic_write(path: Path, payload: Any) -> None:
    """Serialize to a temp file in the same dir, then atomically replace."""
    fd, tmp = tempfile.mkstemp(
        prefix=f".{path.stem}_",
        suffix=".tmp",
        dir=str(path.parent),
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


class JsonCollection:
    """A persistent JSON array of dicts, keyed by an ``id`` field."""

    def __init__(self, name: str, lock: threading.RLock | None = None) -> None:
        self.path = DATA_DIR / f"{name}.json"
        self._lock = lock or threading.RLock()
        self._ensure_file()

    def _ensure_file(self) -> None:
        with self._lock:
            if not self.path.exists():
                _atomic_write(self.path, [])

    def _read(self) -> list[dict[str, Any]]:
        try:
            with self.path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
                return data if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError):
            return []

    def _write(self, rows: list[dict[str, Any]]) -> None:
        _atomic_write(self.path, rows)

    # ---- public CRUD over dict rows ----
    def all(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._read()

    def get(self, item_id: str) -> dict[str, Any] | None:
        with self._lock:
            return next((r for r in self._read() if r.get("id") == item_id), None)

    def insert(self, row: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            rows = self._read()
            rows.append(row)
            self._write(rows)
            return row

    def update(self, item_id: str, changes: dict[str, Any]) -> dict[str, Any] | None:
        with self._lock:
            rows = self._read()
            for idx, row in enumerate(rows):
                if row.get("id") == item_id:
                    changes = {**changes, "updated_at": utcnow().isoformat()}
                    rows[idx] = {**row, **changes}
                    self._write(rows)
                    return rows[idx]
            return None

    def delete(self, item_id: str) -> bool:
        with self._lock:
            rows = self._read()
            remaining = [r for r in rows if r.get("id") != item_id]
            if len(remaining) == len(rows):
                return False
            self._write(remaining)
            return True

    def load_into(self, model: type[T], target: dict[str, T]) -> None:
        """Hydrate an in-memory dict[id -> model] from disk."""
        with self._lock:
            target.clear()
            for row in self._read():
                try:
                    obj = model.model_validate(row)
                    target[obj.id] = obj  # type: ignore[attr-defined]
                except Exception:
                    # Skip corrupt rows rather than crashing startup.
                    continue

    def replace_all(self, rows: list[dict[str, Any]]) -> None:
        with self._lock:
            self._write(rows)


_modules_collection = JsonCollection("code_modules")
_apis_collection = JsonCollection("api_dictionary")
_groups_collection = JsonCollection("api_groups")
_api_versions_collection = JsonCollection("api_versions")
_workflows_collection = JsonCollection("workflows")
_runs_collection = JsonCollection("runs")


class JsonDocument:
    """A single JSON document on disk (P5: versioned workbench layout).

    Unlike ``JsonCollection`` (an array of keyed rows), the workbench layout is
    one object. Writes are atomic and serialized, so the debounced auto-save
    from the canvas cannot corrupt the file.
    """

    def __init__(self, name: str) -> None:
        self.path = DATA_DIR / f"{name}.json"
        self._lock = threading.RLock()
        if not self.path.exists():
            _atomic_write(self.path, {})

    def get(self) -> dict[str, Any]:
        with self._lock:
            try:
                with self.path.open("r", encoding="utf-8") as fh:
                    data = json.load(fh)
                    return data if isinstance(data, dict) else {}
            except (OSError, json.JSONDecodeError):
                return {}

    def put(self, doc: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            _atomic_write(self.path, doc)
            return doc

    def clear(self) -> None:
        with self._lock:
            _atomic_write(self.path, {})


_layout_document = JsonDocument("workbench_layout")
