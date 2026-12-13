"""P5 end-to-end regression: module -> API -> node -> orchestration ->
workbench wiring -> run -> progress / failure -> deliverable.

Run: cd backend && .venv/Scripts/python.exe -m pytest ../tests/test_p5.py -q

This is the acceptance chain from the phase plan (section 6), plus the
delivery-form checks: versioned layout on disk, /admin + SPA coexistence,
file links and the mirror service.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
sys.path.insert(0, BACKEND_DIR)

_root = tempfile.mkdtemp(prefix="xore_p5_")
os.environ["XORE_DATA_DIR"] = os.path.join(_root, "data")
os.environ["XORE_FILE_ROOT"] = os.path.join(_root, "files")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402


def _client():
    from app.core import persistence, store
    from app.services.runner import progress_hub, scheduler

    scheduler.stop_all()
    for collection in (
        persistence._modules_collection,
        persistence._apis_collection,
        persistence._groups_collection,
        persistence._api_versions_collection,
        persistence._workflows_collection,
        persistence._runs_collection,
    ):
        collection.replace_all([])
    persistence._layout_document.clear()
    for bucket in (
        store._modules,
        store._apis,
        store._groups,
        store._api_slugs,
        store._workflows,
        store._runs,
    ):
        bucket.clear()
    progress_hub._snapshots.clear()
    progress_hub._subscribers.clear()
    return TestClient(create_app())


def _published_api(c, slug: str, code: str, group_id: str | None = None, schema=None) -> tuple[str, str]:
    module = c.post("/api/v1/code-modules", json={"name": slug, "code": code}).json()
    payload = {"name": slug, "slug": slug, "module_id": module["id"]}
    if group_id:
        payload["group_id"] = group_id
    if schema:
        payload["schema"] = schema
    api = c.post("/api/v1/api-dictionary", json=payload)
    assert api.status_code == 201, api.text
    api_id = api.json()["id"]
    published = c.put(f"/api/v1/api-dictionary/{api_id}", json={"status": "published"})
    assert published.status_code == 200 and published.json()["status"] == "published"
    return api_id, module["id"]


def _workflow(c, name: str = "wf") -> str:
    return c.post("/api/v1/workflows", json={"name": name}).json()["id"]


def _node(node_id: str, name: str, api_id: str, params: list[dict], x: int = 0) -> dict:
    return {
        "id": node_id,
        "type": "api",
        "name": name,
        "apiId": api_id,
        "params": params,
        "position": {"x": x, "y": 0},
    }


def _widget(wid: str, wtype: str, props: dict, x: int) -> dict:
    return {
        "id": wid,
        "type": wtype,
        "props": props,
        "bounds": {"x": x, "y": 0, "width": 220, "height": 110},
        "groupId": None,
        "schemaVersion": 1,
    }


def _edge(eid: str, src: str, dst: str, kind: str, field: str, field_type: str) -> dict:
    return {
        "id": eid,
        "from": {"widgetId": src, "port": "default"},
        "to": {"widgetId": dst, "port": "default"},
        "binding": {"kind": kind, "field": field, "fieldType": field_type},
    }


def test_full_delivery_chain_and_restart():
    """The acceptance chain, including persisted layout + run after restart."""
    c = _client()

    # 1. attribution group (display-only, single-direction ownership)
    group = c.post("/api/v1/api-groups", json={"name": "数据处理"}).json()
    assert group["id"]

    # 2. code module (first-class, schema declared in code)
    add_code = (
        '# @schema: {"inputs":[{"name":"a","type":"number","required":true},'
        '{"name":"b","type":"number","required":true}],'
        '"outputs":[{"name":"result","type":"number"}]}\n'
        'result = inputs["a"] + inputs["b"]\n'
    )
    add_id, module_id = _published_api(c, "p5_add", add_code, group["id"])
    double_id, _ = _published_api(c, "p5_double", 'result = inputs["x"] * 2')

    # 3. dynamic invoke through the unified gateway (not a hot-mounted path)
    called = c.post(f"/invoke/{add_id}", json={"inputs": {"a": 2, "b": 3}})
    assert called.status_code == 200 and called.json()["result"] == 5
    assert called.json()["version"] >= 2  # published = version bump

    # 4. dictionary is the front-end node dictionary (published only on the UI)
    apis = c.get("/api/v1/api-dictionary").json()
    by_id = {a["id"]: a for a in apis}
    assert by_id[add_id]["group_id"] == group["id"]
    modules = c.get("/api/v1/code-modules").json()
    assert next(m for m in modules if m["id"] == module_id)["reuse_count"] >= 1

    # 5. workflow + orchestration: two API nodes with a $node reference
    wf_id = _workflow(c, "联调主流程")
    saved = c.put(
        f"/api/v1/workflows/{wf_id}",
        json={
            "nodes": [
                # deliberately reversed storage order: DAG must follow edges
                _node("n2", "double", double_id, [{"name": "x", "ref": "{{$node.n1.result}}"}]),
                _node("n1", "add", add_id, [{"name": "a", "value": 1}, {"name": "b", "value": 2}]),
            ],
            "edges": [{"id": "e1", "source": "n1", "target": "n2"}],
        },
    )
    assert saved.status_code == 200, saved.text

    # 6. workbench wiring: input -> button (override), button -> displays
    layout = {
        "schemaVersion": 1,
        "widgets": [
            _widget("w_in", "input", {"label": "加数 a", "defaultValue": "40"}, 0),
            _widget("w_btn", "workflow_button", {"name": "联调主流程", "workflowId": wf_id}, 260),
            _widget("w_out", "text_display", {"label": "结果"}, 520),
            _widget("w_img", "image_display", {"label": "图片"}, 780),
            _widget("w_list", "list", {"label": "状态"}, 1040),
        ],
        "edges": [
            _edge("e_in", "w_in", "w_btn", "input", "a", "number"),
            _edge("e_out", "w_btn", "w_out", "result", "double", "number"),
            _edge("e_img", "w_btn", "w_img", "result", "file_url", "url"),
            _edge("e_state", "w_btn", "w_list", "state", "", "state"),
        ],
    }
    put = c.put("/api/v1/workbench/layout", json=layout)
    assert put.status_code == 200, put.text
    assert put.json()["schemaVersion"] == 1
    assert {e["id"] for e in put.json()["edges"]} == {"e_in", "e_out", "e_img", "e_state"}

    # 7. run with the override the canvas would collect (only this run)
    run = c.post(
        f"/api/v1/workflows/{wf_id}/execute?wait=true",
        json={"overrides": {"a": 40}},
    )
    assert run.status_code == 200, run.text
    run_id = run.json()["runId"]
    record = c.get(f"/api/v1/runs/{run_id}").json()
    assert record["state"] == "success" and record["done"] == 2
    # (40 + 2) * 2 = 84 -> bound text display receives 84
    assert record["result"]["outputs"]["double"] == 84
    assert c.get(f"/api/v1/runs/{run_id}/progress").json()["done"] == 2

    definition = c.get(f"/api/v1/workflows/{wf_id}").json()
    first = next(n for n in definition["nodes"] if n["id"] == "n1")
    assert first["params"][0]["value"] == 1  # override never written back
    preview = c.get(f"/api/v1/workflows/{wf_id}/preview").json()
    assert preview["nodeCount"] == 2 and preview["lastRunState"] == "success"

    # 8. restart: every persisted entity (incl. layout + run) comes back
    from app.core import store

    for bucket in (store._workflows, store._runs, store._apis, store._modules, store._groups):
        bucket.clear()
    store._workbench_layout.widgets.clear()
    store._workbench_layout.edges.clear()
    c2 = TestClient(create_app())
    assert any(a["id"] == add_id for a in c2.get("/api/v1/api-dictionary").json())
    assert any(m["id"] == module_id for m in c2.get("/api/v1/code-modules").json())
    assert any(g["id"] == group["id"] for g in c2.get("/api/v1/api-groups").json())
    assert c2.get(f"/api/v1/workflows/{wf_id}").json()["id"] == wf_id
    assert c2.get(f"/api/v1/runs/{run_id}").json()["result"]["outputs"]["double"] == 84
    restored = c2.get("/api/v1/workbench/layout").json()
    assert len(restored["widgets"]) == 5 and len(restored["edges"]) == 4
    assert next(e for e in restored["edges"] if e["id"] == "e_img")["binding"]["fieldType"] == "url"


def test_layout_migration_and_version_guard():
    c = _client()
    # v0 layout (no per-widget schemaVersion) is migrated on read
    old = {
        "schemaVersion": 0,
        "widgets": [
            {"id": "old", "type": "label", "props": {"text": "hi"},
             "bounds": {"x": 0, "y": 0, "width": 100, "height": 40}},
        ],
        "edges": [],
    }
    assert c.put("/api/v1/workbench/layout", json=old).status_code == 200
    migrated = c.get("/api/v1/workbench/layout").json()
    assert migrated["schemaVersion"] == 1
    assert migrated["widgets"][0]["schemaVersion"] == 1
    # a newer layout must be rejected rather than silently dropped
    future = {**old, "schemaVersion": 999}
    res = c.put("/api/v1/workbench/layout", json=future)
    assert res.status_code == 409 and "newer" in res.text


def test_failure_reaches_display_and_progress_replay():
    with _client() as c:
        fail_id, _ = _published_api(c, "p5_boom", 'raise ValueError("连接超时")')
        wf_id = _workflow(c, "失败联调")
        c.put(
            f"/api/v1/workflows/{wf_id}",
            json={"nodes": [_node("bad", "数据清洗", fail_id, [])]},
        )
        layout = {
            "schemaVersion": 1,
            "widgets": [
                _widget("btn", "workflow_button", {"name": "失败联调", "workflowId": wf_id}, 0),
                _widget("out", "text_display", {"label": "结果"}, 260),
            ],
            "edges": [_edge("e", "btn", "out", "result", "数据清洗", "string")],
        }
        assert c.put("/api/v1/workbench/layout", json=layout).status_code == 200

        run_id = c.post(f"/api/v1/workflows/{wf_id}/execute?wait=true", json={}).json()["runId"]
        record = c.get(f"/api/v1/runs/{run_id}").json()
        assert record["state"] == "failed"
        assert "连接超时" in record["error"]
        assert record["result"]["error"] == record["error"]
        assert record["failedNodeId"] == "bad"
        assert record["result"]["outputs"] == {}

        # reconnect replays the terminal snapshot immediately (run_id isolated)
        with c.websocket_connect(f"/ws/run/{run_id}/progress") as ws:
            replay = ws.receive_json()
            assert replay["state"] == "failed" and "连接超时" in (replay["error"] or "")
            assert replay["runId"] == run_id


def test_delivery_surfaces_files_mirror_admin_and_spa():
    c = _client()

    # API results carry url text, not binary; /files/{id} serves the bytes
    upload = c.post("/api/v1/files", files={"file": ("note.txt", b"xore-p5", "text/plain")})
    assert upload.status_code == 200, upload.text
    link = upload.json()["url"]
    assert link.startswith("/files/")
    fetched = c.get(link)
    assert fetched.status_code == 200 and fetched.content == b"xore-p5"

    # mirror fixed service + seeded standard dynamic API (no built-in special case)
    transports = c.get("/api/v1/mirror/transports").json()["transports"]
    assert "mock" in transports
    assert c.post("/api/v1/mirror/sessions/P5DEVICE/open?transport=mock").status_code == 200
    assert c.get("/api/v1/mirror/status").json()
    assert c.post("/api/v1/mirror/sessions/P5DEVICE/close").status_code == 200
    mirror_api = next(
        a for a in c.get("/api/v1/api-dictionary").json()
        if a["slug"] == "screen_mirror_status"
    )
    invoked = c.post(f"/invoke/{mirror_api['id']}", json={"inputs": {"serial": "P5DEVICE"}}).json()
    assert invoked["success"] and invoked["result"]["serial"] == "P5DEVICE"

    # delivered form: independent admin page + SPA served from the same backend
    admin = c.get("/admin")
    assert admin.status_code == 200 and "Xore" in admin.text
    assert c.get("/").status_code == 200
    assert c.get("/health").status_code == 200
    assert c.get("/api/v1/info").status_code == 200


def test_dictionary_guards_and_gray_out_rule():
    c = _client()
    module = c.post("/api/v1/code-modules", json={"name": "g", "code": "result = 1"}).json()
    # slug whitelist + duplicate protection
    assert c.post("/api/v1/api-dictionary", json={
        "name": "bad", "slug": "Bad-Slug", "module_id": module["id"]
    }).status_code == 422
    created = c.post("/api/v1/api-dictionary", json={
        "name": "draft", "slug": "p5_draft", "module_id": module["id"]
    })
    assert created.status_code == 201
    assert c.post("/api/v1/api-dictionary", json={
        "name": "dup", "slug": "p5_draft", "module_id": module["id"]
    }).status_code == 409

    # server-side re-check of the gray-out rule when saving orchestration
    wf_id = _workflow(c, "guard")
    res = c.put(f"/api/v1/workflows/{wf_id}", json={
        "nodes": [_node("d", "draft node", created.json()["id"], [])]
    })
    assert res.status_code == 409 and "unpublished" in res.text

    # group deletion -> APIs become ungrouped, never cascade-deleted
    group = c.post("/api/v1/api-groups", json={"name": "临时分组"}).json()
    api_id, _ = _published_api(c, "p5_grouped", "result = 7", group["id"])
    assert c.delete(f"/api/v1/api-groups/{group['id']}").json()["apis_set_ungrouped"] is True
    assert next(a for a in c.get("/api/v1/api-dictionary").json() if a["id"] == api_id)["group_id"] is None


def test_progress_during_run_is_run_id_isolated():
    with _client() as c:
        api_id, _ = _published_api(c, "p5_slow", "import time\ntime.sleep(0.6)\nresult = 9")
        wf_id = _workflow(c, "slow")
        c.put(f"/api/v1/workflows/{wf_id}", json={
            "nodes": [_node("s", "slow", api_id, [])]
        })
        run_id = c.post(f"/api/v1/workflows/{wf_id}/execute", json={}).json()["runId"]
        with c.websocket_connect(f"/ws/run/{run_id}/progress") as ws:
            first = ws.receive_json()
            assert first["runId"] == run_id and first["state"] in ("pending", "running")
        deadline = time.time() + 5
        while time.time() < deadline:
            if c.get(f"/api/v1/runs/{run_id}").json()["state"] == "success":
                break
            time.sleep(0.05)
        assert c.get(f"/api/v1/runs/{run_id}").json()["result"]["outputs"]["slow"] == 9
