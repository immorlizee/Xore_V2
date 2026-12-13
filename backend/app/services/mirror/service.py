"""Screen-mirror service (independent, protocol-isolated).

The workflow main line never touches this directly — screen viewing is exposed
as a standard dynamic API (code module -> API -> dictionary) for wiring nodes.
This service provides the underlying fixed capability + WS frame source.
"""

from __future__ import annotations

import asyncio
from typing import AsyncIterator

from app.services.mirror.transports import (
    MirrorFrame,
    TransportAdapter,
    get_transport,
    list_transports,
)


class MirrorService:
    def __init__(self) -> None:
        self._sessions: dict[str, TransportAdapter] = {}

    def available_transports(self) -> list[str]:
        return list_transports()

    async def open(self, serial: str, transport: str = "mock", **options) -> TransportAdapter:
        cls = get_transport(transport)
        if cls is None:
            raise ValueError(f"unknown transport '{transport}'; available: {list_transports()}")
        # Replace existing session for this serial.
        if serial in self._sessions:
            await self.close(serial)
        adapter = cls(serial, **options)
        await adapter.connect()
        self._sessions[serial] = adapter
        return adapter

    async def close(self, serial: str) -> bool:
        adapter = self._sessions.pop(serial, None)
        if adapter:
            await adapter.disconnect()
            return True
        return False

    async def frames(self, serial: str) -> AsyncIterator[MirrorFrame]:
        adapter = self._sessions.get(serial)
        if not adapter or not adapter.connected:
            raise RuntimeError(f"no active mirror session for '{serial}'")
        async for frame in adapter.frames():
            yield frame

    def status(self, serial: str | None = None) -> dict:
        if serial:
            adapter = self._sessions.get(serial)
            return adapter.status() if adapter else {"serial": serial, "connected": False}
        return {
            "transports": self.available_transports(),
            "sessions": [a.status() for a in self._sessions.values()],
        }


mirror_service = MirrorService()
