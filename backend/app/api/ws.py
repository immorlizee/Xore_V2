"""WebSocket routers: run progress + screen mirror stream.

P3 implements run_id-isolated progress with snapshot replay on reconnect.
The screen stream is wired to MirrorService / TransportAdapter.
"""

from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.services.mirror import mirror_service
from app.services.runner import progress_hub

router = APIRouter(tags=["ws"])


@router.websocket("/ws/run/{run_id}/progress")
async def run_progress(ws: WebSocket, run_id: str) -> None:
    """Push progress for one run; a reconnect immediately replays its snapshot."""
    await ws.accept()
    try:
        await progress_hub.subscribe(run_id, ws)
    except WebSocketDisconnect:
        pass


@router.websocket("/ws/screen/{serial}")
async def screen_stream(ws: WebSocket, serial: str) -> None:
    """Stream mirror frames over WS. Query ?transport=mock opens a session on demand."""
    await ws.accept()
    transport = ws.query_params.get("transport", "mock")
    opened_here = False
    try:
        adapter = mirror_service.status(serial)
        if not adapter.get("connected"):
            await mirror_service.open(serial, transport=transport)
            opened_here = True
        async for frame in mirror_service.frames(serial):
            import base64

            await ws.send_json(
                {
                    "serial": serial,
                    "seq": frame.meta.get("seq"),
                    "mime": frame.mime,
                    "data": base64.b64encode(frame.data).decode("ascii"),
                    "width": frame.width,
                    "height": frame.height,
                }
            )
    except Exception as exc:  # noqa: BLE001 - report transport errors to client
        await ws.send_json({"error": f"{exc.__class__.__name__}: {exc}"})
    finally:
        if opened_here:
            await mirror_service.close(serial)
