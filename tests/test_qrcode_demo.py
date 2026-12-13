"""QR-code demo chain: sandbox module -> dynamic API -> workflow -> workbench image.

The module encodes text into a real QR Code PNG using only standard-library
code inside the sandbox, returns a /files/{id} url through the controlled file
bridge, and the workbench image widget renders that url.

Run: cd backend && .venv/Scripts/python.exe -m pytest ../tests/test_qrcode_demo.py -q
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

_root = tempfile.mkdtemp(prefix="xore_qr_")
os.environ["XORE_DATA_DIR"] = os.path.join(_root, "data")
os.environ["XORE_FILE_ROOT"] = os.path.join(_root, "files")

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.main import create_app  # noqa: E402
from app.sandbox.executor import execute_code, extract_schema  # noqa: E402

MODULE_CODE = (ROOT / "scripts" / "qrcode_demo_module.py").read_text(encoding="utf-8")


def _client() -> TestClient:
    from app.core import persistence, store
    from app.services.runner import progress_hub, scheduler

    scheduler.stop_all()
    for collection in (
        persistence._modules_collection, persistence._apis_collection,
        persistence._groups_collection, persistence._api_versions_collection,
        persistence._workflows_collection, persistence._runs_collection,
    ):
        collection.replace_all([])
    persistence._layout_document.clear()
    for bucket in (store._modules, store._apis, store._groups, store._api_slugs,
                   store._workflows, store._runs):
        bucket.clear()
    store._workbench_layout.widgets.clear()
    store._workbench_layout.edges.clear()
    progress_hub._snapshots.clear()
    progress_hub._subscribers.clear()
    return TestClient(create_app())


def _decode_qr(png_bytes: bytes, quiet: int = 4) -> tuple[str, bool, bool]:
    """Decode QR matrix from our generated PNG; return (text, format_ok, ecc_ok)."""
    img = Image.open(io.BytesIO(png_bytes)).convert("L")
    # module size derived from PNG width: width = (size + 2*quiet) * scale;
    # seed generator uses scale=8, so scale is inferred from the IHDR width.
    scale = 8
    size = img.size[0] // scale - 2 * quiet
    mat = [
        [1 if img.getpixel(((c + quiet) * scale + scale // 2,
                            (r + quiet) * scale + scale // 2)) < 128 else 0
         for c in range(size)]
        for r in range(size)
    ]

    bits = 0
    for i in range(6):
        bits |= mat[8][i] << i
    bits |= mat[8][7] << 6
    bits |= mat[8][8] << 7
    bits |= mat[7][8] << 8
    for i in range(9, 15):
        bits |= mat[14 - i][8] << i
    codeword = bits ^ 0x5412
    mask_pattern = (codeword >> 10) & 7
    rem = codeword
    for i in range(14, 9, -1):
        if rem & (1 << i):
            rem ^= 0x537 << (i - 10)
    format_ok = rem == 0

    reserved = [[False] * size for _ in range(size)]
    def finder(r0, c0):
        for r in range(-1, 8):
            for c in range(-1, 8):
                rr, cc = r0 + r, c0 + c
                if 0 <= rr < size and 0 <= cc < size:
                    reserved[rr][cc] = True
    finder(0, 0)
    finder(0, size - 7)
    finder(size - 7, 0)
    for i in range(8, size - 8):
        reserved[6][i] = reserved[i][6] = True
    version = (size - 17) // 4
    align = {2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34]}.get(version, [])
    for r in align:
        for c in align:
            if (r <= 8 and c <= 8) or (r <= 8 and c >= size - 9) or (r >= size - 9 and c <= 8):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    reserved[r + dr][c + dc] = True
    reserved[size - 8][8] = True
    for i in range(9):
        reserved[8][i] = reserved[i][8] = True
    for i in range(size - 8, size):
        reserved[8][i] = reserved[i][8] = True

    def mask_on(m, r, c):
        return [
            (r + c) % 2 == 0, r % 2 == 0, c % 3 == 0, (r + c) % 3 == 0,
            (r // 2 + c // 3) % 2 == 0, (r * c) % 2 + (r * c) % 3 == 0,
            ((r * c) % 2 + (r * c) % 3) % 2 == 0,
            ((r + c) % 2 + (r * c) % 3) % 2 == 0,
        ][m]

    for r in range(size):
        for c in range(size):
            if not reserved[r][c] and mask_on(mask_pattern, r, c):
                mat[r][c] ^= 1

    codewords = []
    right = size - 1
    up = True
    while right >= 1:
        if right == 6:
            right = 5
        for v in range(size):
            row = size - 1 - v if up else v
            for col in (right, right - 1):
                if not reserved[row][col]:
                    codewords.append(mat[row][col])
        up = not up
        right -= 2
    # save data bit list BEFORE grouping into bytes to avoid remainder loss
    data_bits = codewords[:]
    cw = []
    for i in range(0, len(data_bits) - 7, 8):
        byte = 0
        for bit in data_bits[i:i + 8]:
            byte = (byte << 1) | bit
        cw.append(byte)

    exp = [0] * 512
    log = [0] * 256
    x = 1
    for i in range(255):
        exp[i] = x
        log[x] = i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    ecc_ok = True
    for i in range(7):
        root = exp[i]
        s = 0
        for byte in cw:
            prod = 0 if s == 0 else exp[log[s] + log[root]]
            s = prod ^ byte
        if s != 0:
            ecc_ok = False

    first = cw[0]
    mode = first >> 4
    count = ((first & 0x0F) << 4) | (cw[1] >> 4)
    chars = []
    acc = (cw[1] & 0x0F) << 4
    for byte in cw[2:]:
        chars.append(acc | (byte >> 4))
        acc = (byte & 0x0F) << 4
        if len(chars) >= count:
            break
    text = bytes(chars[:count]).decode("utf-8", errors="replace") if mode == 4 else ""
    return text, format_ok, ecc_ok


def test_module_schema_and_sandbox_file_bridge():
    schema = extract_schema(MODULE_CODE)
    assert schema["inputs"][0]["name"] == "text"
    assert schema["outputs"][0] == {
        "name": "result", "type": "url", "required": False,
        "description": "二维码 PNG 的静态地址 /files/{id}",
    }

    run = execute_code(MODULE_CODE, {"text": "Xore_V2 QR test"}, timeout=20)
    assert run.success and run.error is None, run.error
    assert run.result.startswith("/files/"), run.result
    assert run.extras.get("text") == "Xore_V2 QR test"

    from app.services.files import get_file
    meta = get_file(run.result.rsplit("/", 1)[-1])
    assert meta and meta["mime"] == "image/png" and meta["filename"] == "qrcode.png"


def test_generated_png_is_a_valid_scannable_qr():
    run = execute_code(MODULE_CODE, {"text": "Xore_V2 QR test"}, timeout=20)
    assert run.success
    from app.services.files import get_file
    meta = get_file(run.result.rsplit("/", 1)[-1])
    png = Path(meta["path"]).read_bytes()
    assert png.startswith(b"\x89PNG\r\n\x1a\n")

    decoded, format_ok, ecc_ok = _decode_qr(png)
    assert format_ok, "QR format information failed BCH check"
    assert ecc_ok, "Reed-Solomon syndromes are non-zero"
    assert decoded == "Xore_V2 QR test", decoded


def test_full_chain_api_workflow_workbench_image():
    c = _client()
    module = c.post("/api/v1/code-modules", json={"name": "qrcode_demo_module", "code": MODULE_CODE})
    assert module.status_code == 201, module.text
    module_id = module.json()["id"]

    api = c.post("/api/v1/api-dictionary", json={
        "name": "文本转二维码", "slug": "qrcode_demo", "module_id": module_id,
    })
    assert api.status_code == 201, api.text
    api_id = api.json()["id"]
    # API-level schema is the optional form override; the module declaration
    # is the default inherited by /invoke.
    assert module.json()["declaredSchema"]["outputs"][0]["type"] == "url"
    assert c.put(f"/api/v1/api-dictionary/{api_id}", json={"status": "published"}).status_code == 200

    invoked = c.post(f"/invoke/{api_id}", json={"inputs": {"text": "网关直调测试"}})
    assert invoked.status_code == 200, invoked.text
    assert invoked.json()["success"] and invoked.json()["validation"]["valid"]

    wf = c.post("/api/v1/workflows", json={"name": "二维码测试工作流"})
    wf_id = wf.json()["id"]
    assert c.put(f"/api/v1/workflows/{wf_id}", json={
        "nodes": [{
            "id": "qr_node", "type": "api", "name": "二维码", "apiId": api_id,
            "params": [{"name": "text", "value": "Xore_V2 二维码联调测试"}],
            "position": {"x": 0, "y": 0},
        }],
        "edges": [],
    }).status_code == 200

    layout = {
        "schemaVersion": 1,
        "widgets": [
            {"id": "qr_input", "type": "input", "props": {"label": "测试文本", "defaultValue": "Xore_V2 二维码联调测试"},
             "bounds": {"x": 0, "y": 0, "width": 220, "height": 110}, "groupId": None, "schemaVersion": 1},
            {"id": "qr_button", "type": "workflow_button", "props": {"name": "二维码测试工作流", "workflowId": wf_id},
             "bounds": {"x": 260, "y": 0, "width": 240, "height": 130}, "groupId": None, "schemaVersion": 1},
            {"id": "qr_image", "type": "image_display", "props": {"label": "二维码"},
             "bounds": {"x": 560, "y": 0, "width": 220, "height": 220}, "groupId": None, "schemaVersion": 1},
        ],
        "edges": [
            {"id": "e_in", "from": {"widgetId": "qr_input", "port": "default"},
             "to": {"widgetId": "qr_button", "port": "default"},
             "binding": {"kind": "input", "field": "text", "fieldType": "string"}},
            {"id": "e_img", "from": {"widgetId": "qr_button", "port": "default"},
             "to": {"widgetId": "qr_image", "port": "default"},
             "binding": {"kind": "result", "field": "二维码", "fieldType": "url"}},
        ],
    }
    assert c.put("/api/v1/workbench/layout", json=layout).status_code == 200
    restored = c.get("/api/v1/workbench/layout").json()
    img_edge = next(e for e in restored["edges"] if e["id"] == "e_img")
    assert img_edge["binding"]["fieldType"] == "url"
    assert any(w["id"] == img_edge["to"]["widgetId"] and w["type"] == "image_display"
               for w in restored["widgets"])

    run = c.post(f"/api/v1/workflows/{wf_id}/execute?wait=true",
                 json={"overrides": {"text": "工作台覆盖文本"}})
    assert run.status_code == 200, run.text
    record = c.get(f"/api/v1/runs/{run.json()['runId']}").json()
    assert record["state"] == "success" and record["done"] == 1
    url = record["result"]["outputs"]["二维码"]  # bound by node name
    assert url.startswith("/files/")
    fetched = c.get(url)
    assert fetched.status_code == 200 and fetched.content.startswith(b"\x89PNG")
    decoded, format_ok, ecc_ok = _decode_qr(fetched.content)
    assert format_ok and ecc_ok and decoded == "工作台覆盖文本"

    # overrides are never persisted into the workflow definition
    definition = c.get(f"/api/v1/workflows/{wf_id}").json()
    assert definition["nodes"][0]["params"][0]["value"] == "Xore_V2 二维码联调测试"
