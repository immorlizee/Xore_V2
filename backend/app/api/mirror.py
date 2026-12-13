"""Mirror management API (fixed service, NOT in the dynamic API dictionary)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.services.mirror import mirror_service

router = APIRouter(prefix="/api/v1/mirror", tags=["mirror-service"])


@router.get("/transports", summary="List available mirror transports")
def transports() -> dict:
    return {"transports": mirror_service.available_transports()}


@router.get("/status", summary="Mirror service status")
def status() -> dict:
    return mirror_service.status()


@router.post("/sessions/{serial}/open", summary="Open a mirror session")
async def open_session(serial: str, transport: str = "mock") -> dict:
    try:
        adapter = await mirror_service.open(serial, transport=transport)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc))
    return adapter.status()


@router.post("/sessions/{serial}/close", summary="Close a mirror session")
async def close_session(serial: str) -> dict:
    closed = await mirror_service.close(serial)
    if not closed:
        raise HTTPException(404, "session not found")
    return {"closed": serial}
