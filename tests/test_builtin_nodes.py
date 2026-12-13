"""Built-in (n8n-style) node regression tests.

Verifies that catalog nodes are real executable operations, not decorative UI:
- every op exposed by the front-end catalog has a backend implementation
- op round-trips through the workflow PUT contract and the DAG engine
- representative ops produce correct values and can be chained via $node refs
"""

from __future__ import annotations

import asyncio
import os
import re
import sys
import tempfile
import time

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
sys.path.insert(0, BACKEND_DIR)

_root = tempfile.mkdtemp(prefix="xore_builtin_")
os.environ["XORE_DATA_DIR"] = os.path.join(_root, "data")
os.environ["XORE_FILE_ROOT"] = os.path.join(_root, "files")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402
from app.services.runner.builtin import OPS, BuiltinError, run_builtin  # noqa: E402

CATALOG = os.path.join(
    os.path.dirname(__file__), "..", "desktop", "frontend", "src", "components", "workflow", "nodeCatalog.ts"
)


def _run(op: str, inputs: dict):
    return asyncio.run(run_builtin(op, inputs))[0]


def _client():
    from app.core import persistence, store
    from app.services.runner import progress_hub, scheduler

    scheduler.stop_all()
    for collection in (
        persistence._modules_collection, persistence._apis_collection,
        persistence._groups_collection, persistence._api_versions_collection,
        persistence._workflows_collection, persistence._runs_collection,
    ):
        collection.replace_all([])
    for bucket in (
        store._modules, store._apis, store._groups, store._api_slugs,
        store._workflows, store._runs,
    ):
        bucket.clear()
    progress_hub._snapshots.clear()
    progress_hub._subscribers.clear()
    return TestClient(create_app())


def test_catalog_ops_all_implemented():
    """Every builtin op shown in the picker must exist in the runner."""
    source = open(CATALOG, "r", encoding="utf-8").read()
    # Each spec is a single-line object literal; legacy node types and the
    # subworkflow dispatcher are not OPS entries.
    specs = re.findall(r"\{\s*key: \"([^\"]+)\"[^\n]*\}", source)
    ops = {
        key for key, block in re.findall(r"\{\s*key: \"([^\"]+)\"([^\n]*)\}", source)
        if "nodeType:" not in block and "dispatch:" not in block
    }
    assert specs, "catalog parsing found no node specs"
    implemented = set(OPS) | {"wait", "http_request"}
    missing = ops - implemented
    assert not missing, f"catalog exposes unimplemented ops: {sorted(missing)}"
    assert len(ops) >= 25, f"expected a substantial builtin catalog, got {len(ops)}"


def test_flow_and_transform_ops():
    items = [{"n": 3, "tag": "a"}, {"n": 1, "tag": "b"}, {"n": 2, "tag": "a"}]

    assert _run("filter", {"items": items, "field": "tag", "operator": "eq", "value": "a"}) == [items[0], items[2]]
    assert _run("sort", {"items": items, "field": "n", "order": "asc"})[0]["n"] == 1
    assert len(_run("limit", {"items": items, "count": 2})) == 2
    assert _run("aggregate", {"items": items, "field": "n", "action": "sum"})["value"] == 6
    assert len(_run("remove_duplicates", {"items": items, "field": "tag"})) == 2

    branch = _run("if", {"items": items, "field": "n", "operator": "gt", "value": 1})
    assert branch["matched"] and branch["branch"] == "true" and len(branch["result"]) == 2

    edited = _run("edit_fields", {"items": items, "fields": {"extra": 9}, "mode": "merge"})
    assert all(row["extra"] == 9 for row in edited)
    assert _run("rename_keys", {"items": [items[0]], "mapping": {"n": "num"}})[0]["num"] == 3
    assert _run("split_in_batches", {"items": items, "batchSize": 2})["batchCount"] == 2
    assert len(_run("summarize", {"items": items, "groupBy": "tag", "action": "count"})) == 2
    assert _run("split_out", {"items": [{"xs": [1, 2]}], "field": "xs"})[0]["xs"] == 1

    routes = _run("switch", {"items": items, "rules": [
        {"field": "tag", "operator": "eq", "value": "a", "output": "A"},
        {"field": "tag", "operator": "eq", "value": "b", "output": "B"},
    ]})["routes"]
    assert len(routes["A"]) == 2 and len(routes["B"]) == 1

    diff = _run("compare_datasets", {
        "left": items, "right": [items[0], {"n": 9, "tag": "z"}], "field": "tag",
    })
    assert "z" in str(diff["added"])


def test_format_and_utility_ops():
    assert _run("crypto", {"action": "sha256", "value": "abc"})["digest"].startswith("ba7816bf")
    assert _run("crypto", {"action": "b64decode", "value": "aGk="})["text"] == "hi"
    packed = _run("compression", {"action": "compress", "value": "hello"})["data"]
    assert _run("compression", {"action": "decompress", "value": packed})["text"] == "hello"
    assert "T" in _run("date_time", {"action": "now"})["iso"]
    assert _run("html", {"action": "to_text", "value": "<b>hi</b>"})["text"] == "hi"
    assert "<strong>x</strong>" in _run("markdown", {"value": "**x**"})["html"]
    assert _run("xml", {"value": "<r><a>1</a></r>"})["data"]["a"] == "1"
    assert _run("merge", {"sources": [[1, 2], [3]], "mode": "append"}) == [1, 2, 3]
    assert _run("noop", {"x": 1}) == {"x": 1}
    assert set(_run("execution_data", {"x": 1})["keys"]) == {"x"}

    file_result = _run("convert_to_file", {"content": {"a": 1}, "filename": "a.json"})
    assert file_result["url"].startswith("/files/")
    extracted = _run("extract_from_file", {"url": file_result["url"]})
    assert extracted["json"] == {"a": 1}

    try:
        _run("stop_and_error", {"message": "halt"})
    except BuiltinError as exc:
        assert "halt" in str(exc)
    else:
        raise AssertionError("stop_and_error should raise")


def test_builtin_node_roundtrip_and_dag_execution():
    """A builtin node with `op` survives PUT and executes with $node chaining."""
    c = _client()
    wf = c.post("/api/v1/workflows", json={"name": "builtin-chain"}).json()["id"]
    payload = {
        "nodes": [
            {
                "id": "n_filter", "type": "builtin", "op": "filter", "name": "Filter",
                "params": [
                    {"name": "items", "value": [{"v": 5}, {"v": 1}, {"v": 3}]},
                    {"name": "field", "value": "v"},
                    {"name": "operator", "value": "gt"},
                    {"name": "value", "value": 2},
                ],
                "position": {"x": 0, "y": 0},
            },
            {
                "id": "n_limit", "type": "builtin", "op": "limit", "name": "Limit",
                "params": [
                    {"name": "items", "ref": "{{$node.n_filter.result}}"},
                    {"name": "count", "value": 1},
                ],
                "position": {"x": 200, "y": 0},
            },
        ],
        "edges": [{"id": "e1", "source": "n_filter", "target": "n_limit"}],
    }
    response = c.put(f"/api/v1/workflows/{wf}", json=payload)
    assert response.status_code == 200, response.text
    saved = c.get(f"/api/v1/workflows/{wf}").json()
    assert [n["op"] for n in saved["nodes"]] == ["filter", "limit"]

    run_id = c.post(f"/api/v1/workflows/{wf}/execute", json={"overrides": {}}).json()["runId"]
    deadline = time.time() + 8
    record = None
    while time.time() < deadline:
        record = c.get(f"/api/v1/runs/{run_id}").json()
        if record["state"] in ("success", "failed", "cancelled"):
            break
        time.sleep(0.05)
    assert record and record["state"] == "success", record
    outputs = record["result"]["outputs"]
    assert outputs == {"Limit": [{"v": 5}]}, outputs
