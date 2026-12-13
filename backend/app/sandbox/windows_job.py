"""Best-effort memory cap for sandbox children on Windows via Job Objects.

Windows has no POSIX ``resource.setrlimit``. We place the child process into a
Job Object with JOB_OBJECT_LIMIT_JOB_MEMORY so that allocations beyond the cap
fail (surfaced as MemoryError in the child, captured as a normal sandbox error).

Everything here is defensive: if any Win32 call fails, ``apply_job_memory_limit``
returns False and the caller continues with timeout-only enforcement. Nothing in
this module may crash the executor.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Any

_IS_WINDOWS = __import__("os").name == "nt"

# Job Object limit flags / info class
JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200
JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
JobObjectExtendedLimitInformation = 9


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", wintypes.ULARGE_INTEGER),
        ("WriteOperationCount", wintypes.ULARGE_INTEGER),
        ("OtherOperationCount", wintypes.ULARGE_INTEGER),
        ("ReadTransferCount", wintypes.ULARGE_INTEGER),
        ("WriteTransferCount", wintypes.ULARGE_INTEGER),
        ("OtherTransferCount", wintypes.ULARGE_INTEGER),
    ]


class _BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong),
        ("PerJobUserTimeLimit", ctypes.c_longlong),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.POINTER(ctypes.c_size_t)),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BASIC_LIMIT_INFORMATION),
        ("IoInfo", _IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def apply_job_memory_limit(proc: Any, memory_mb: int) -> bool:
    """Assign ``proc`` (a subprocess.Popen) to a Job Object capped at ``memory_mb``.

    Returns True if the limit was applied, False otherwise (non-fatal).
    """
    if not _IS_WINDOWS or memory_mb <= 0:
        return False
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
        job = kernel32.CreateJobObjectW(None, None)
        if not job or job == ctypes.c_void_p(-1).value:
            return False

        info = _EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = (
            JOB_OBJECT_LIMIT_JOB_MEMORY | JOB_OBJECT_LIMIT_PROCESS_MEMORY
        )
        cap = int(memory_mb) * 1024 * 1024
        info.JobMemoryLimit = cap
        info.ProcessMemoryLimit = cap
        ok = kernel32.SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        if not ok:
            kernel32.CloseHandle(job)
            return False

        handle = wintypes.HANDLE(int(proc._handle))
        assigned = kernel32.AssignProcessToJobObject(job, handle)
        if not assigned:
            kernel32.CloseHandle(job)
            return False
        # Job handle intentionally kept alive by the running child; Windows
        # releases it when the last handle/process closes. Do not close here.
        return True
    except Exception:
        return False
