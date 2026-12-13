"""Health / system info router."""

from __future__ import annotations

from fastapi import APIRouter

from app.core.config import settings

router = APIRouter(tags=["system"])


@router.get("/health", summary="Health check")
def health() -> dict:
    return {"status": "ok", "app": settings.app_name, "version": settings.app_version}


@router.get("/api/v1/info", summary="Backend/middleware info")
def info() -> dict:
    return {
        "app": settings.app_name,
        "version": settings.app_version,
        "layers": ["backend", "middleware"],
        "api_prefix": settings.api_prefix,
    }
