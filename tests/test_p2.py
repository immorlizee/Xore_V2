"""P2 regression tests — dynamic invoke, bidirectional validation, rollback,
mirror service, file storage, admin page.

Run: cd backend && .venv/Scripts/python.exe -m pytest ../tests/test_p2.py -q
"""

from __future__ import annotations

import os
import sys
import tempfile

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
sys.path.insert(0, BACKEND_DIR)

_root = tempfile.mkdtemp(prefix="xore_p2_")
os.environ["XORE_DATA_DIR"] = os.path.join(_root, "data")
os.environ["XORE_FILE_ROOT"] = os.path.join(_root, "files")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402


def _client():
    from app.core import store

    for d in (store._apis, store._groups, store._modules, store._api_slugs):
        d.clear()
    return TestClient(create_app())


def _make_api(c, code, inputs, outputs, slug="test_api", publish=True):
    m = c.post("/api/v1/code-modules", json={"name": "m", "code": code}).json()
    body = {
        "name": "A",
        "slug": slug,
        "module_id": m["id"],
        "schema": {"inputs": inputs, "outputs": outputs},
    }
    a = c.post("/api/v1/api-dictionary", json=body).json()
    if publish:
        c.put(f"/api/v1/api-dictionary/{a['id']}", json={"status": "published"})
        a["status"] = "published"
    return m, a


def test_invoke_success_and_form_override():
    c = _client()
    code = '# @schema: {"inputs":[{"name":"name","type":"string","required":true}]}\nresult = inputs["name"] + "!"'
    _, a = _make_api(
        c, code,
        [{"name": "name", "type": "string", "required": True}],
        [{"name": "result", "type": "string"}],
        slug="invoke_ok",
    )
    r = c.post(f"/invoke/{a['id']}", json={"inputs": {"name": "hi"}})
    assert r.json()["success"] and r.json()["result"] == "hi!"


def test_input_validation_required_and_type():
    c = _client()
    code = 'result = inputs["n"]'
    _, a = _make_api(c, code, [{"name": "n", "type": "number", "required": True}], [], slug="input_val")
    r = c.post(f"/invoke/{a['id']}", json={"inputs": {}})
    assert not r.json()["success"] and "required" in r.json()["error"]
    r = c.post(f"/invoke/{a['id']}", json={"inputs": {"n": "abc"}})
    assert not r.json()["success"] and "expects number" in r.json()["error"]


def test_output_validation():
    c = _client()
    _, a = _make_api(c, "result = 42", [], [{"name": "result", "type": "string"}], slug="out_val")
    r = c.post(f"/invoke/{a['id']}", json={"inputs": {}})
    assert not r.json()["success"] and "output validation" in r.json()["error"]


def test_rollback():
    c = _client()
    _, a = _make_api(c, "result = 1", [], [], slug="rollback_api")
    aid = a["id"]
    c.put(f"/api/v1/api-dictionary/{aid}", json={"name": "v2name"})
    rb = c.post(f"/api/v1/api-dictionary/{aid}/rollback?version=1").json()
    assert rb["name"] == "A" and rb["version"] >= 2


def test_persistence_restart():
    c = _client()
    _, a = _make_api(c, "result = 1", [], [], slug="persist_api")
    from app.core import store

    for d in (store._apis, store._groups, store._modules, store._api_slugs):
        d.clear()
    c2 = TestClient(create_app())
    assert any(x["slug"] == "persist_api" for x in c2.get("/api/v1/api-dictionary").json())


def test_mirror_service_and_seeded_api():
    c = _client()
    assert "mock" in c.get("/api/v1/mirror/transports").json()["transports"]
    assert c.post("/api/v1/mirror/sessions/d1/open?transport=mock").status_code == 200
    seeded = [a for a in c.get("/api/v1/api-dictionary").json() if a["slug"] == "screen_mirror_status"]
    assert len(seeded) == 1 and seeded[0]["status"] == "published"
    r = c.post(f"/invoke/{seeded[0]['id']}", json={"inputs": {"serial": "d1"}})
    assert r.json()["success"]


def test_file_upload_and_traversal():
    c = _client()
    r = c.post("/api/v1/files", files={"file": ("a.txt", b"hello", "text/plain")})
    meta = r.json()
    assert meta["url"].startswith("/files/")
    assert c.get(meta["url"]).content == b"hello"
    from app.services.files import get_file

    assert get_file("../bad") is None
    assert get_file("ZZZZZZZZZZZZZZZZ") is None


def test_admin_page():
    c = _client()
    r = c.get("/admin")
    assert r.status_code == 200 and "中间层管理" in r.text and "网关校验" in r.text
