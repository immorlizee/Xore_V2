"""Mock transport — generates tiny placeholder frames for offline dev/testing."""

from __future__ import annotations

import asyncio
from typing import AsyncIterator

from app.services.mirror.transports.base import MirrorFrame, TransportAdapter


class MockTransport(TransportAdapter):
    name = "mock"

    async def connect(self) -> None:
        self._connected = True

    async def frames(self) -> AsyncIterator[MirrorFrame]:
        # A minimal valid 1x1 JPEG; real transports yield device frames here.
        jpeg = bytes.fromhex(
            "ffd8ffe000104a46494600010100000100010000"
            "ffdb004300ffffffffffffffffffffffffffffffff"
            "ffc0000b080001000101011100"
            "ffc400140001000000000000000000000000000009"
            "ffda0008010100003f00d2cf20ffd9"
        )
        idx = 0
        while self._connected:
            yield MirrorFrame(serial=self.serial, data=jpeg, meta={"seq": idx})
            idx += 1
            await asyncio.sleep(float(self.options.get("interval", 1.0)))

    async def disconnect(self) -> None:
        self._connected = False
