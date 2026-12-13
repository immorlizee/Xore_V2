"""Scrcpy transport (scaffold).

Real deployments launch scrcpy and read its MJPEG/H264 stream. This scaffold
documents the extension point; without a device it reports unavailable instead
of crashing. Swapping this class is the only change needed to move transports.
"""

from __future__ import annotations

import shutil
from typing import AsyncIterator

from app.services.mirror.transports.base import MirrorFrame, TransportAdapter


class ScrcpyTransport(TransportAdapter):
    name = "scrcpy"

    async def connect(self) -> None:
        if shutil.which("scrcpy") is None:
            raise RuntimeError("scrcpy binary not found on PATH")
        # TODO(deploy): launch `scrcpy --serial X --v4l2-sink ...` and open stream.
        self._connected = True

    async def frames(self) -> AsyncIterator[MirrorFrame]:
        # TODO(deploy): decode and yield MirrorFrame from the device stream.
        if False:
            yield MirrorFrame(serial=self.serial, data=b"")
        return
        yield  # pragma: no cover

    async def disconnect(self) -> None:
        self._connected = False
