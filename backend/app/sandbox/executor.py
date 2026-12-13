"""Parent-side sandbox executor (P1).

Runs user code in a separate, isolated Python process:
- ``-I`` (isolated mode): ignores PYTHON* env vars and user site-packages.
- Restricted builtins + guarded imports inside the child (see child_runner).
- Wall-clock timeout with hard kill (process tree on Windows).
- Best-effort CPU/memory rlimits inside the child.
- All I/O via one JSON object on stdin/stdout; no shared filesystem writes.

Public API:
    execute_code(code, inputs, timeout, memory_mb) -> SandboxResult
    extract_schema(code) -> dict with inputs/outputs field lists
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import Any

from app.sandbox.child_runner import CHILD_RUNNER_SOURCE
from app.sandbox.windows_job import apply_job_memory_limit

# Hard ceilings — a single call can never exceed these, regardless of request.
MAX_TIMEOUT_S = 30.0
MAX_MEMORY_MB = 512

# Controlled artefact output (sandbox never writes files itself).
_ALLOWED_FILE_MIME = {
    "image/png", "image/jpeg", "image/gif", "image/webp",
    "text/plain", "application/octet-stream",
}
_MAX_ARTEFACT_BYTES = 8 * 1024 * 1024


def _replace_tokens(value: Any, mapping: dict[str, str]) -> Any:
    """Recursively swap ``@@XORE_FILE_n@@`` placeholders for real urls."""
    if isinstance(value, str):
        for token, url in mapping.items():
            if token in value:
                value = value.replace(token, url)
        return value
    if isinstance(value, list):
        return [_replace_tokens(item, mapping) for item in value]
    if isinstance(value, dict):
        return {key: _replace_tokens(item, mapping) for key, item in value.items()}
    return value


def _materialise_files(requests: list[dict[str, Any]]) -> tuple[dict[str, str], list[str]]:
    """Decode validated base64 payloads and write them into the file workspace."""
    from app.services.files import put_file  # lazy: avoid import cycles at module load

    mapping: dict[str, str] = {}
    errors: list[str] = []
    for index, request in enumerate(requests or []):
        token = f"@@XORE_FILE_{index}@@"
        try:
            mime = str(request.get("mime") or "application/octet-stream")
            if mime not in _ALLOWED_FILE_MIME:
                raise ValueError(f"mime '{mime}' is not allowed")
            raw = base64.b64decode(str(request.get("data_b64") or ""), validate=True)
            if not raw:
                raise ValueError("empty artefact")
            if len(raw) > _MAX_ARTEFACT_BYTES:
                raise ValueError("artefact exceeds 8MB limit")
            meta = put_file(raw, str(request.get("filename") or "file.bin"), mime)
            mapping[token] = meta["url"]
        except (ValueError, binascii.Error, TypeError) as exc:
            errors.append(f"file #{index}: {exc}")
    return mapping, errors


@dataclass
class SandboxResult:
    success: bool
    result: Any = None
    extras: dict[str, Any] = field(default_factory=dict)
    logs: str = ""
    error: str | None = None
    duration_ms: int = 0
    timed_out: bool = False
    limits_applied: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "result": self.result,
            "extras": self.extras,
            "logs": self.logs,
            "error": self.error,
            "duration_ms": self.duration_ms,
            "timed_out": self.timed_out,
            "limits_applied": self.limits_applied,
        }


def execute_code(
    code: str,
    inputs: dict[str, Any] | None = None,
    timeout: float = 10.0,
    memory_mb: int = 256,
) -> SandboxResult:
    """Execute ``code`` in an isolated subprocess and return a structured result."""
    started = time.perf_counter()
    timeout = max(0.1, min(float(timeout), MAX_TIMEOUT_S))
    memory_mb = max(0, min(int(memory_mb), MAX_MEMORY_MB))

    if not code or not code.strip():
        return SandboxResult(success=True, result=None, logs="(empty code)")

    payload = json.dumps(
        {
            "code": code,
            "inputs": inputs or {},
            "limits": {
                "memory_mb": memory_mb,
                "cpu_seconds": timeout,
            },
        },
        ensure_ascii=False,
    )

    proc: subprocess.Popen | None = None
    try:
        creationflags = 0
        if os.name == "nt":
            # CREATE_NEW_PROCESS_GROUP -> kill whole group on timeout.
            creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        proc = subprocess.Popen(
            [sys.executable, "-I", "-c", CHILD_RUNNER_SOURCE],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=creationflags,
        )
        # Windows: enforce memory cap via Job Object (POSIX uses child rlimits).
        job_applied = apply_job_memory_limit(proc, memory_mb)
        try:
            stdout, stderr = proc.communicate(
                input=payload.encode("utf-8"), timeout=timeout
            )
        except subprocess.TimeoutExpired:
            _hard_kill(proc)
            duration = int((time.perf_counter() - started) * 1000)
            return SandboxResult(
                success=False,
                error=f"execution timed out after {timeout}s (process killed)",
                duration_ms=duration,
                timed_out=True,
            )

        duration = int((time.perf_counter() - started) * 1000)
        out_text = (stdout or b"").decode("utf-8", errors="replace").strip()
        err_text = (stderr or b"").decode("utf-8", errors="replace").strip()

        if proc.returncode != 0:
            return SandboxResult(
                success=False,
                error=(err_text or f"child exited with {proc.returncode}")[:4000],
                logs=out_text[:4000],
                duration_ms=duration,
            )

        try:
            parsed = json.loads(out_text)
        except json.JSONDecodeError:
            return SandboxResult(
                success=False,
                error="invalid JSON from sandbox child",
                logs=(out_text or err_text)[:4000],
                duration_ms=duration,
            )

        limits = list(parsed.get("limits", []))
        if job_applied:
            limits.append(f"job_mem<{memory_mb}MB")

        result = parsed.get("result")
        extras = dict(parsed.get("extras", {}) or {})
        mapping, file_errors = _materialise_files(list(parsed.get("file_requests") or []))
        if mapping:
            result = _replace_tokens(result, mapping)
            extras = _replace_tokens(extras, mapping)
        if file_errors:
            extras["fileErrors"] = file_errors

        return SandboxResult(
            success=bool(parsed.get("success")),
            result=result,
            extras=extras,
            logs=parsed.get("logs", ""),
            error=parsed.get("error"),
            duration_ms=duration,
            limits_applied=limits,
        )
    except Exception as exc:  # noqa: BLE001 - surface any launcher failure
        if proc is not None:
            _hard_kill(proc)
        return SandboxResult(
            success=False,
            error=f"sandbox launcher error: {exc.__class__.__name__}: {exc}",
            duration_ms=int((time.perf_counter() - started) * 1000),
        )


def _hard_kill(proc: subprocess.Popen) -> None:
    """Kill the child (and its group on Windows), best effort."""
    try:
        if os.name == "nt":
            subprocess.call(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            proc.kill()
        proc.wait(timeout=2)
    except Exception:
        pass


# ---- schema declaration extraction (code-first, form can override in P2) ----
import re  # noqa: E402

_SCHEMA_RE = re.compile(
    r"#\s*@schema\s*:\s*(\{.*\})", re.IGNORECASE
)
_DOC_INPUT_RE = re.compile(
    r"@param\s+(\w+)\s*\{?(\w+)?\}?\s*-?\s*(.*)", re.IGNORECASE
)
_DOC_OUTPUT_RE = re.compile(
    r"@return\s*\{?(\w+)?\}?\s*-?\s*(.*)", re.IGNORECASE
)


def extract_schema(code: str) -> dict[str, Any]:
    """Extract declared schema from a ``# @schema: {...}`` comment or docstring tags.

    Returns ``{"inputs": [...], "outputs": [...]}`` with SchemaField-shaped dicts.
    Invalid declarations are ignored (never crash module creation).
    """
    result: dict[str, Any] = {"inputs": [], "outputs": []}

    match = _SCHEMA_RE.search(code or "")
    if match:
        try:
            declaration = json.loads(match.group(1))
            for f in declaration.get("inputs", []):
                result["inputs"].append(_norm_field(f))
            for f in declaration.get("outputs", []):
                result["outputs"].append(_norm_field(f))
            if result["inputs"] or result["outputs"]:
                return result
        except (json.JSONDecodeError, AttributeError, TypeError):
            pass

    for m in _DOC_INPUT_RE.finditer(code or ""):
        result["inputs"].append(
            _norm_field(
                {"name": m.group(1), "type": m.group(2) or "string", "description": m.group(3).strip()}
            )
        )
    for m in _DOC_OUTPUT_RE.finditer(code or ""):
        result["outputs"].append(
            _norm_field({"name": "result", "type": m.group(1) or "string", "description": m.group(2).strip()})
        )
    return result


def _norm_field(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        return {"name": raw, "type": "string", "required": False}
    if not isinstance(raw, dict):
        return {"name": "field", "type": "string", "required": False}
    name = str(raw.get("name", "field"))
    ftype = str(raw.get("type", "string")).lower()
    allowed = {"string", "number", "boolean", "url", "object", "array"}
    if ftype not in allowed:
        ftype = "string"
    return {
        "name": name,
        "type": ftype,
        "required": bool(raw.get("required", False)),
        **({"description": str(raw["description"])} if raw.get("description") else {}),
        **({"default": raw["default"]} if "default" in raw else {}),
    }
