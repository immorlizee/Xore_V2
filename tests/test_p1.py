"""P1 regression tests — code module persistence + sandbox executor.

Run:  cd backend && .venv/Scripts/python.exe -m pytest ../tests/test_p1.py -q
Or:   cd backend && .venv/Scripts/python.exe ../tests/run_p1.py  (no pytest needed)
"""

from __future__ import annotations

import os
import sys
import tempfile

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
sys.path.insert(0, BACKEND_DIR)

# Isolate persistence to a temp dir before importing app modules.
os.environ["XORE_DATA_DIR"] = tempfile.mkdtemp(prefix="xore_p1_")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402


def _client():
    from app.core import store

    store._modules.clear()
    return TestClient(create_app())


def test_sandbox_normal_and_inputs():
    from app.sandbox import execute_code

    r = execute_code("result = inputs['a'] + inputs['b']", {"a": 3, "b": 4})
    assert r.success and r.result == 7


def test_sandbox_timeout_hard_kill():
    import time

    from app.sandbox import execute_code

    t0 = time.time()
    r = execute_code("while True: pass", timeout=1.0)
    assert r.timed_out and not r.success
    assert time.time() - t0 < 3.0, "timeout must hard-kill promptly"


def test_sandbox_blocks_dangerous_import():
    from app.sandbox import execute_code

    r = execute_code("import os\nresult = os.getcwd()")
    assert not r.success and "not allowed" in (r.error or "")


def test_sandbox_allows_safe_import():
    from app.sandbox import execute_code

    r = execute_code("import math\nresult = math.sqrt(16)")
    assert r.success and r.result == 4.0


def test_sandbox_utf8_chinese_roundtrip():
    """Windows child must decode UTF-8 stdin explicitly, not locale GBK."""
    from app.sandbox import execute_code

    r = execute_code('result = inputs["name"] + "已连接"', {"name": "设备"})
    assert r.success and r.result == "设备已连接"


def test_schema_extraction():
    from app.sandbox import extract_schema

    code = '# @schema: {"inputs":[{"name":"x","type":"number"}]}\nresult = x'
    s = extract_schema(code)
    assert s["inputs"][0]["name"] == "x" and s["inputs"][0]["type"] == "number"


def test_module_crud_execute_and_persistence():
    c = _client()
    r = c.post(
        "/api/v1/code-modules",
        json={"name": "adder", "code": "result = inputs['a']+inputs['b']"},
    )
    assert r.status_code == 201
    mid = r.json()["id"]
    assert c.get(f"/api/v1/code-modules/{mid}").status_code == 200
    ex = c.post(
        f"/api/v1/code-modules/{mid}/execute", json={"inputs": {"a": 20, "b": 22}}
    )
    assert ex.json()["result"] == 42

    # simulate restart
    from app.core import store

    store._modules.clear()
    c2 = TestClient(create_app())
    mods = c2.get("/api/v1/code-modules").json()
    assert any(m["id"] == mid for m in mods), "module must survive restart"


def test_bound_module_delete_guard():
    c = _client()
    m = c.post("/api/v1/code-modules", json={"name": "m", "code": "result=1"}).json()
    c.post("/api/v1/api-dictionary", json={"name": "A", "slug": "guard_api", "module_id": m["id"]})
    assert c.delete(f"/api/v1/code-modules/{m['id']}").status_code == 409
