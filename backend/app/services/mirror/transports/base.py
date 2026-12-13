"""TransportAdapter protocol — pluggable screen-mirror transports.

Swapping Scrcpy / virtual display / mock never touches the workflow main line:
the mirror service depends only on this interface.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, AsyncIterator


@dataclass
class MirrorFrame:
    """A single screen frame delivered by a transport."""

    serial: str
    data: bytes
    mime: str = "image/jpeg"
    width: int = 0
    height: int = 0
    meta: dict[str, Any] = field(default_factory=dict)


class TransportAdapter(ABC):
    """Abstract transport: connect -> stream frames -> disconnect."""

    name: str = "base"

    def __init__(self, serial: str, **options: Any) -> None:
        self.serial = serial
        self.options = options
        self._connected = False

    @abstractmethod
    async def connect(self) -> None:
        """Establish the transport link for the given device serial."""

    @abstractmethod
    def frames(self) -> AsyncIterator[MirrorFrame]:
        """Yield frames as they arrive."""

    @abstractmethod
    async def disconnect(self) -> None:
        """Tear down the transport link."""

    @property
    def connected(self) -> bool:
        return self._connected

    def status(self) -> dict[str, Any]:
        return {
            "transport": self.name,
            "serial": self.serial,
            "connected": self._connected,
            "options": self.options,
        }
