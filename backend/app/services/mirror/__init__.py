"""Screen-mirror service — transport-agnostic, protocol-isolated."""

from app.services.mirror.service import MirrorService, mirror_service

__all__ = ["MirrorService", "mirror_service"]
