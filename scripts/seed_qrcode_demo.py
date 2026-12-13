"""Seed the 'text -> QR code -> workbench image' end-to-end demo workflow.

Creates (idempotently) in the DEFAULT backend data directory:
  1. code module  : scripts/qrcode_demo_module.py (pure stdlib QR encoder)
  2. dynamic API  : slug 'qrcode_demo' (slug whitelist + published)
  3. workflow     : '二维码测试工作流' with one API node named '二维码'
  4. workbench    : input -> button (override 'text'), button -> image/text display

Run with the backend STOPPED so no other process writes the JSON files:
    cd backend
    .venv/Scripts/python.exe ../scripts/seed_qrcode_demo.py

Then start with scripts\\start.bat, open the workbench, type text into the
input box and click the '二维码测试工作流' button. The QR code appears in the
image display widget, rendered from the /files/{id} url returned by the API.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402

MODULE_NAME = "qrcode_demo_module"
API_SLUG = "qrcode_demo"
WORKFLOW_NAME = "二维码测试工作流"
NODE_NAME = "二维码"
SAMPLE_TEXT = "Xore_V2 二维码联调测试"

MODULE_FILE = ROOT / "scripts" / "qrcode_demo_module.py"


def _find_by_name(rows: list[dict], name: str) -> dict | None:
    return next((row for row in rows if row.get("name") == name), None)


def main() -> None:
    code = MODULE_FILE.read_text(encoding="utf-8")
    if "# @schema:" not in code:
        raise SystemExit(f"{MODULE_FILE} is missing its # @schema declaration")

    with TestClient(create_app()) as c:
        # ---- 1. code module (first-class, schema declared in code) ----
        modules = c.get("/api/v1/code-modules").json()
        module = _find_by_name(modules, MODULE_NAME)
        if module:
            module_id = module["id"]
            c.put(f"/api/v1/code-modules/{module_id}", json={"code": code})
            print(f"[reused] code module  {module_id}")
        else:
            created = c.post(
                "/api/v1/code-modules", json={"name": MODULE_NAME, "code": code}
            )
            assert created.status_code == 201, created.text
            module_id = created.json()["id"]
            print(f"[created] code module {module_id}")

        # ---- 2. dynamic API (slug whitelist + published) ----
        apis = c.get("/api/v1/api-dictionary").json()
        api = next((a for a in apis if a.get("slug") == API_SLUG), None)
        if api:
            api_id = api["id"]
            print(f"[reused] dynamic API  {api_id} (slug={API_SLUG})")
        else:
            created = c.post(
                "/api/v1/api-dictionary",
                json={"name": "文本转二维码", "slug": API_SLUG, "module_id": module_id},
            )
            assert created.status_code == 201, created.text
            api_id = created.json()["id"]
            print(f"[created] dynamic API {api_id} (slug={API_SLUG})")
        published = c.put(f"/api/v1/api-dictionary/{api_id}", json={"status": "published"})
        assert published.status_code == 200, published.text

        # ---- 3. workflow: one API node, name is the output key used by UI ----
        workflows = c.get("/api/v1/workflows").json()
        wf = _find_by_name(workflows, WORKFLOW_NAME)
        if wf:
            wf_id = wf["id"]
            print(f"[reused] workflow     {wf_id}")
        else:
            created = c.post("/api/v1/workflows", json={"name": WORKFLOW_NAME})
            assert created.status_code == 201, created.text
            wf_id = created.json()["id"]
            print(f"[created] workflow    {wf_id}")
        saved = c.put(
            f"/api/v1/workflows/{wf_id}",
            json={
                "nodes": [
                    {
                        "id": "qr_node",
                        "type": "api",
                        "name": NODE_NAME,
                        "apiId": api_id,
                        "params": [{"name": "text", "value": SAMPLE_TEXT}],
                        "position": {"x": 0, "y": 0},
                    }
                ],
                "edges": [],
            },
        )
        assert saved.status_code == 200, saved.text

        # ---- 4. workbench layout: input -> button -> image + text display ----
        layout = {
            "schemaVersion": 1,
            "widgets": [
                {"id": "qr_title", "type": "label", "props": {"text": "文本 → 二维码（测试工作流）"},
                 "bounds": {"x": 40, "y": 30, "width": 760, "height": 50}, "groupId": None, "schemaVersion": 1},
                {"id": "qr_input", "type": "input", "props": {"label": "测试文本", "defaultValue": SAMPLE_TEXT},
                 "bounds": {"x": 40, "y": 110, "width": 280, "height": 110}, "groupId": None, "schemaVersion": 1},
                {"id": "qr_button", "type": "workflow_button",
                 "props": {"name": WORKFLOW_NAME, "workflowId": wf_id, "label": "工作流按钮"},
                 "bounds": {"x": 370, "y": 100, "width": 240, "height": 130}, "groupId": None, "schemaVersion": 1},
                {"id": "qr_image", "type": "image_display", "props": {"label": "二维码图片 · 结果 url"},
                 "bounds": {"x": 670, "y": 90, "width": 220, "height": 220}, "groupId": None, "schemaVersion": 1},
                {"id": "qr_text", "type": "text_display", "props": {"label": "静态地址 · /files/{id}"},
                 "bounds": {"x": 920, "y": 110, "width": 300, "height": 110}, "groupId": None, "schemaVersion": 1},
            ],
            "edges": [
                {"id": "qr_e_in", "from": {"widgetId": "qr_input", "port": "default"},
                 "to": {"widgetId": "qr_button", "port": "default"},
                 "binding": {"kind": "input", "field": "text", "fieldType": "string"}},
                {"id": "qr_e_img", "from": {"widgetId": "qr_button", "port": "default"},
                 "to": {"widgetId": "qr_image", "port": "default"},
                 "binding": {"kind": "result", "field": NODE_NAME, "fieldType": "url"}},
                {"id": "qr_e_txt", "from": {"widgetId": "qr_button", "port": "default"},
                 "to": {"widgetId": "qr_text", "port": "default"},
                 "binding": {"kind": "result", "field": NODE_NAME, "fieldType": "string"}},
            ],
        }
        put = c.put("/api/v1/workbench/layout", json=layout)
        assert put.status_code == 200, put.text

        # ---- 5. smoke: execute the workflow with a custom text ----
        run = c.post(
            f"/api/v1/workflows/{wf_id}/execute?wait=true",
            json={"overrides": {"text": "Xore_V2 端到端验证"}},
        )
        assert run.status_code == 200, run.text
        record = c.get(f"/api/v1/runs/{run.json()['runId']}").json()
        url = record["result"]["outputs"][NODE_NAME]
        assert record["state"] == "success" and url.startswith("/files/"), record
        fetch = c.get(url)
        assert fetch.status_code == 200 and fetch.content.startswith(b"\x89PNG"), url

        print(f"[ok] workflow      {wf_id}")
        print(f"[ok] layout        {len(layout['widgets'])} widgets / {len(layout['edges'])} edges")
        print(f"[ok] smoke run     {record['state']} -> {url} ({len(fetch.content)} bytes PNG)")
        print("Done. Start the app with scripts\\start.bat and open the workbench.")


if __name__ == "__main__":
    main()
