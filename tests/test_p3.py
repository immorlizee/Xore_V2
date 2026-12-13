"""P3 regression tests — DAG runner, $node context, overrides, subworkflows,
progress events, timer trigger and persistence.

Run: cd backend && .venv/Scripts/python.exe -m pytest ../tests/test_p3.py -q
"""

from __future__ import annotations

import os
import sys
import tempfile
import time

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
sys.path.insert(0, BACKEND_DIR)

_root = tempfile.mkdtemp(prefix="xore_p3_")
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


def _api(c, slug: str, code: str) -> str:
    module = c.post("/api/v1/code-modules", json={"name": slug, "code": code}).json()
    api = c.post(
        "/api/v1/api-dictionary",
        json={"name": slug, "slug": slug, "module_id": module["id"]},
    ).json()
    c.put(f"/api/v1/api-dictionary/{api['id']}", json={"status": "published"})
    return api["id"]


def _workflow(c, name: str = "wf") -> str:
    return c.post("/api/v1/workflows", json={"name": name}).json()["id"]


def _wait_run(c, run_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        record = c.get(f"/api/v1/runs/{run_id}").json()
        if record["state"] in ("success", "failed", "cancelled"):
            return record
        time.sleep(0.05)
    raise AssertionError("run did not finish in time")


def test_dag_order_node_reference_and_overrides():
    c = _client()
    double = _api(c, "double_p3", 'result = inputs["a"] * 2')
    add = _api(c, "add_p3", 'result = inputs["x"] + inputs["b"]')
    wf_id = _workflow(c, "dag")

    c.put(
        f"/api/v1/workflows/{wf_id}",
        json={
            # node order is deliberately reversed: the runner must follow edges,
            # not the order nodes happen to be stored in.
            "nodes": [
                {
                    "id": "n2",
                    "type": "api",
                    "name": "add",
                    "apiId": add,
                    "params": [
                        {"name": "x", "ref": "{{$node.n1.result}}"},
                        {"name": "b", "value": 1},
                    ],
                    "position": {"x": 100, "y": 0},
                },
                {
                    "id": "n1",
                    "type": "api",
                    "name": "double",
                    "apiId": double,
                    "params": [{"name": "a", "value": 3}],
                    "position": {"x": 0, "y": 0},
                },
            ],
            "edges": [{"id": "e1", "source": "n1", "target": "n2"}],
        },
    )

    response = c.post(
        f"/api/v1/workflows/{wf_id}/execute?wait=true",
        json={"overrides": {"a": 5}},
    ).json()
    assert response["state"] == "success"
    record = c.get(f"/api/v1/runs/{response['runId']}").json()
    assert record["result"]["outputs"]["add"] == 11
    assert record["done"] == 2 and record["total"] == 2

    # overrides must never be written back into the workflow definition
    definition = c.get(f"/api/v1/workflows/{wf_id}").json()
    first_node = next(n for n in definition["nodes"] if n["id"] == "n1")
    assert first_node["params"][0]["value"] == 3


def test_failure_replaces_output_and_reaches_progress():
    c = _client()
    failing = _api(c, "boom_p3", 'raise ValueError("boom")')
    wf_id = _workflow(c, "failing")
    c.put(
        f"/api/v1/workflows/{wf_id}",
        json={
            "nodes": [
                {
                    "id": "bad",
                    "type": "api",
                    "name": "bad node",
                    "apiId": failing,
                    "params": [],
                    "position": {"x": 0, "y": 0},
                }
            ]
        },
    )
    run_id = c.post(f"/api/v1/workflows/{wf_id}/execute?wait=true", json={}).json()["runId"]
    record = c.get(f"/api/v1/runs/{run_id}").json()
    assert record["state"] == "failed"
    assert "boom" in record["error"]
    assert record["result"]["error"] == record["error"]
    assert record["result"]["outputs"] == {}
    assert record["lastNode"] == "bad node"

    from app.services.runner import progress_hub

    snapshot = progress_hub.snapshot(run_id)
    assert snapshot is not None and snapshot.state.value == "failed"
    assert "boom" in (snapshot.error or "")


def test_subworkflow_created_with_node_and_executed():
    c = _client()
    parent_id = _workflow(c, "parent")
    created = c.post(
        f"/api/v1/workflows/{parent_id}/subworkflows",
        json={"name": "child", "position": {"x": 40, "y": 40}},
    ).json()
    child_id = created["childWorkflowId"]
    assert created["parentWorkflowId"] == parent_id

    parent = c.get(f"/api/v1/workflows/{parent_id}").json()
    assert any(n["id"] == created["nodeId"] and n["type"] == "subworkflow" for n in parent["nodes"])

    c.put(
        f"/api/v1/workflows/{child_id}",
        json={
            "nodes": [
                {
                    "id": "inner",
                    "type": "code",
                    "name": "inner code",
                    "code": 'result = inputs["n"] * 3',
                    "params": [{"name": "n", "value": 7}],
                    "position": {"x": 0, "y": 0},
                }
            ]
        },
    )
    # Override the subworkflow node's own parameter -> injected into child.
    c.put(
        f"/api/v1/workflows/{parent_id}",
        json={
            "nodes": [
                {
                    **parent["nodes"][0],
                    "params": [{"name": "n", "value": 1}],
                }
            ]
        },
    )
    run_id = c.post(
        f"/api/v1/workflows/{parent_id}/execute?wait=true",
        json={"overrides": {"n": 4}},
    ).json()["runId"]
    record = c.get(f"/api/v1/runs/{run_id}").json()
    assert record["state"] == "success"
    assert record["result"]["outputs"]["child"]["inner code"] == 12


def test_timer_node_and_periodic_trigger():
    # context manager keeps the TestClient portal loop alive for the timer task
    with _client() as c:
        wf_id = _workflow(c, "timed")
        c.put(
            f"/api/v1/workflows/{wf_id}",
            json={
                "nodes": [
                    {
                        "id": "tick",
                        "type": "timer",
                        "name": "tick",
                        "timerExpr": "every 1s",
                        "params": [],
                        "position": {"x": 0, "y": 0},
                    }
                ]
            },
        )
        assert c.get(f"/api/v1/workflows/{wf_id}/schedule").json() is None
        info = c.put(
            f"/api/v1/workflows/{wf_id}/schedule",
            json={"intervalSeconds": 1, "enabled": True},
        ).json()
        assert info["enabled"] and info["intervalSeconds"] == 1

        deadline = time.time() + 4
        timer_runs = []
        while time.time() < deadline:
            timer_runs = [
                r for r in c.get(f"/api/v1/workflows/{wf_id}/runs").json()
                if r["triggeredBy"] == "timer"
            ]
            if timer_runs:
                break
            time.sleep(0.1)
        assert timer_runs and timer_runs[0]["state"] in ("success", "pending", "running")
        assert c.delete(f"/api/v1/workflows/{wf_id}/schedule").json()["stopped"] is True


def test_progress_reconnect_replays_snapshot():
    with _client() as c:
        wf_id = _workflow(c, "slow")
        c.put(
            f"/api/v1/workflows/{wf_id}",
            json={
                "nodes": [
                    {
                        "id": "slow",
                        "type": "code",
                        "name": "slow",
                        "code": "import time\ntime.sleep(1)\nresult = 1",
                        "params": [],
                        "position": {"x": 0, "y": 0},
                    }
                ]
            },
        )
        run_id = c.post(f"/api/v1/workflows/{wf_id}/execute", json={}).json()["runId"]
        with c.websocket_connect(f"/ws/run/{run_id}/progress") as ws:
            first = ws.receive_json()
            assert first["runId"] == run_id and first["state"] in ("running", "pending")
        record = _wait_run(c, run_id)
        assert record["state"] == "success"
        # reconnect after completion: snapshot is replayed immediately
        with c.websocket_connect(f"/ws/run/{run_id}/progress") as ws:
            replay = ws.receive_json()
            assert replay["state"] == "success" and replay["done"] == 1


def test_definition_and_run_survive_restart():
    c = _client()
    wf_id = _workflow(c, "persisted")
    c.put(
        f"/api/v1/workflows/{wf_id}",
        json={
            "nodes": [
                {
                    "id": "ok",
                    "type": "code",
                    "name": "ok",
                    "code": "result = 42",
                    "params": [],
                    "position": {"x": 0, "y": 0},
                }
            ]
        },
    )
    run_id = c.post(f"/api/v1/workflows/{wf_id}/execute?wait=true", json={}).json()["runId"]

    from app.core import store

    for bucket in (store._workflows, store._runs):
        bucket.clear()
    c2 = TestClient(create_app())
    assert any(w["id"] == wf_id for w in c2.get("/api/v1/workflows").json())
    assert c2.get(f"/api/v1/runs/{run_id}").json()["result"]["outputs"]["ok"] == 42


def test_unpublished_api_node_rejected_on_save():
    c = _client()
    module = c.post(
        "/api/v1/code-modules", json={"name": "draft", "code": "result = 1"}
    ).json()
    draft_api = c.post(
        "/api/v1/api-dictionary",
        json={"name": "draft", "slug": "draft_p3", "module_id": module["id"]},
    ).json()
    wf_id = _workflow(c, "guard")
    response = c.put(
        f"/api/v1/workflows/{wf_id}",
        json={
            "nodes": [
                {
                    "id": "draft_node",
                    "type": "api",
                    "name": "draft",
                    "apiId": draft_api["id"],
                    "params": [],
                    "position": {"x": 0, "y": 0},
                }
            ]
        },
    )
    assert response.status_code == 409 and "unpublished" in response.text
