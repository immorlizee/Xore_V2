"""Run progress fan-out with run_id isolation and reconnect replay (P3).

A single snapshot per run_id is retained so a client that reconnects to
``WS /ws/run/{run_id}/progress`` immediately receives the current progress
instead of waiting for the next node transition.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from app.schemas.workbench import ProgressEvent


def _as_json(event: ProgressEvent) -> dict[str, Any]:
    return event.model_dump(mode="json", by_alias=True)


class ProgressHub:
    """In-process pub/sub for run progress. All calls happen on the app loop."""

    def __init__(self) -> None:
        self._snapshots: dict[str, ProgressEvent] = {}
        self._subscribers: dict[str, set[asyncio.Queue]] = {}

    def publish(self, event: ProgressEvent) -> None:
        """Update the run snapshot and fan out to every connected subscriber."""
        self._snapshots[event.run_id] = event
        payload = _as_json(event)
        for queue in tuple(self._subscribers.get(event.run_id, ())):
            queue.put_nowait(payload)

    def snapshot(self, run_id: str) -> ProgressEvent | None:
        """Current snapshot — used for reconnect replay and run queries."""
        return self._snapshots.get(run_id)

    async def subscribe(self, run_id: str, ws: WebSocket) -> None:
        """Stream events until the client disconnects; replay snapshot first."""
        queue: asyncio.Queue = asyncio.Queue()
        self._subscribers.setdefault(run_id, set()).add(queue)

        async def watch_disconnect() -> None:
            try:
                while True:
                    await ws.receive_text()
            except (WebSocketDisconnect, RuntimeError):
                return
            except Exception:  # noqa: BLE001 - any receive failure ends the stream
                return

        watcher = asyncio.create_task(watch_disconnect())
        try:
            snapshot = self._snapshots.get(run_id)
            if snapshot:
                await ws.send_json(_as_json(snapshot))
            while True:
                next_event = asyncio.create_task(queue.get())
                done, _ = await asyncio.wait(
                    {next_event, watcher}, return_when=asyncio.FIRST_COMPLETED
                )
                if watcher in done:
                    next_event.cancel()
                    break
                payload = next_event.result()
                await ws.send_json(payload)
        finally:
            watcher.cancel()
            subscribers = self._subscribers.get(run_id)
            if subscribers:
                subscribers.discard(queue)
                if not subscribers:
                    self._subscribers.pop(run_id, None)


progress_hub = ProgressHub()
