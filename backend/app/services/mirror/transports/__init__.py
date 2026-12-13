"""Transport registry — add new transports here; mirror service stays unchanged."""

from __future__ import annotations

from app.services.mirror.transports.base import MirrorFrame, TransportAdapter
from app.services.mirror.transports.mock import MockTransport
from app.services.mirror.transports.scrcpy import ScrcpyTransport

_REGISTRY: dict[str, type[TransportAdapter]] = {
    MockTransport.name: MockTransport,
    ScrcpyTransport.name: ScrcpyTransport,
}


def get_transport(name: str) -> type[TransportAdapter] | None:
    return _REGISTRY.get(name)


def list_transports() -> list[str]:
    return sorted(_REGISTRY)


def register_transport(cls: type[TransportAdapter]) -> None:
    _REGISTRY[cls.name] = cls


__all__ = [
    "TransportAdapter",
    "MirrorFrame",
    "MockTransport",
    "ScrcpyTransport",
    "get_transport",
    "list_transports",
    "register_transport",
]
