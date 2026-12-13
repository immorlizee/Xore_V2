"""Child-process runner source.

Kept as a plain string so the parent can launch it via ``python -I -c``
without depending on a file on disk. Executed with restricted builtins and
(where the OS supports it) CPU/memory rlimits. Communicates strictly through
one JSON object on stdin and one JSON object on stdout.
"""

CHILD_RUNNER_SOURCE = r'''
import sys
import json
import io
import contextlib

def _apply_limits(cfg):
    """Best-effort resource limits. Ignored on platforms without `resource`."""
    try:
        import resource
    except ImportError:
        return []
    notes = []
    mem_mb = int(cfg.get("memory_mb", 0) or 0)
    cpu_s = float(cfg.get("cpu_seconds", 0) or 0)
    if mem_mb > 0:
        try:
            cap = mem_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
            notes.append("mem<%dMB" % mem_mb)
        except Exception:
            pass
    if cpu_s > 0:
        try:
            secs = int(cpu_s) + 1
            resource.setrlimit(resource.RLIMIT_CPU, (secs, secs + 1))
            notes.append("cpu<%ds" % secs)
        except Exception:
            pass
    return notes

def _safe_builtins():
    """Whitelist of non-dangerous builtins (no open/exec/eval/compile/import hooks)."""
    names = [
        "abs", "all", "any", "bool", "bytes", "chr", "dict", "divmod", "enumerate",
        "filter", "float", "format", "frozenset", "hash", "hex", "int", "isinstance",
        "issubclass", "iter", "len", "list", "map", "max", "min", "next", "object",
        "oct", "ord", "pow", "print", "range", "repr", "reversed", "round", "set",
        "slice", "sorted", "str", "sum", "tuple", "type", "zip", "True", "False", "None",
        "ValueError", "TypeError", "KeyError", "RuntimeError", "Exception", "StopIteration",
    ]
    safe = {}
    for n in names:
        if hasattr(__builtins__, n):
            safe[n] = getattr(__builtins__, n)
        elif isinstance(__builtins__, dict) and n in __builtins__:
            safe[n] = __builtins__[n]
    # Allow explicit, narrow imports of pure-compute stdlib modules only.
    def _guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
        allowed = {
            "math", "json", "statistics", "decimal", "random", "re", "datetime", "time",
            "zlib", "struct", "base64",  # encode-only helpers for generated artefacts
        }
        root = name.split(".")[0]
        if root not in allowed or level != 0:
            raise ImportError("import of '%s' is not allowed in sandbox" % name)
        return __import__(name, globals, locals, fromlist, level)
    safe["__import__"] = _guarded_import
    return safe


class _FileBridge:
    """Controlled file output: the child only submits base64, never touches disk.

    The parent decodes validated requests, writes them into the isolated file
    workspace and replaces the returned tokens with ``/files/{id}`` urls.
    """

    def __init__(self):
        self.requests = []

    def put_file(self, data_b64, filename="file.bin", mime="application/octet-stream"):
        token = "@@XORE_FILE_%d@@" % len(self.requests)
        self.requests.append({
            "data_b64": str(data_b64),
            "filename": str(filename),
            "mime": str(mime),
        })
        return token

def _jsonable(value):
    try:
        json.dumps(value)
        return value
    except Exception:
        return repr(value)

def run():
    out = {"success": False, "result": None, "logs": "", "error": None, "limits": []}
    try:
        # The parent writes JSON as UTF-8; read bytes explicitly so Windows'
        # locale default (GBK/cp936) cannot corrupt Chinese strings.
        raw = sys.stdin.buffer.read().decode("utf-8")
        if not raw:
            out["error"] = "empty stdin payload"
            print(json.dumps(out))
            return
        payload = json.loads(raw)
        code = payload.get("code", "")
        inputs = payload.get("inputs", {})
        out["limits"] = _apply_limits(payload.get("limits", {}))

        bridge = _FileBridge()
        # Use ONE scope for globals+locals: with separate dicts (the classic
        # exec(globals, locals) trap) names imported at module level are not
        # visible inside functions defined by user code.
        local_scope = {
            "__builtins__": _safe_builtins(),
            "inputs": inputs,
            "params": inputs,
            "result": None,
            "xore": bridge,
            "__name__": "__sandbox__",
        }
        buf = io.StringIO()
        exec_error = None
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            try:
                exec(compile(code, "<module>", "exec"), local_scope, local_scope)
            except BaseException as exc:
                exec_error = "%s: %s" % (exc.__class__.__name__, str(exc))

        out["logs"] = buf.getvalue()[-8000:]
        if exec_error:
            out["error"] = exec_error
        else:
            result = local_scope.get("result")
            extras = {}
            for k, v in local_scope.items():
                if k in ("inputs", "params", "result", "xore", "__name__", "__builtins__"):
                    continue
                if k.startswith("_"):
                    continue
                import types
                if isinstance(v, types.ModuleType) or callable(v):
                    continue  # skip imported modules / functions, not real outputs
                try:
                    json.dumps(v)  # keep only genuinely JSON-serializable values
                except Exception:
                    continue
                extras[k] = v
            out["success"] = True
            out["result"] = _jsonable(result)
            out["extras"] = extras
            out["file_requests"] = bridge.requests
    except BaseException as exc:
        out["error"] = "%s: %s" % (exc.__class__.__name__, str(exc))
    print(json.dumps(out, default=str))

if __name__ == "__main__":
    run()
'''
