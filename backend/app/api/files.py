"""Unified static file endpoint — APIs return url strings like /files/{file_id}."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.services.files import get_file, list_files, put_file

router = APIRouter(tags=["files"])


@router.get("/files/{file_id}", summary="Get a stored file by id")
def get_file_endpoint(file_id: str):
    meta = get_file(file_id)
    if not meta:
        raise HTTPException(404, f"file '{file_id}' not found")
    return FileResponse(
        path=meta["path"],
        filename=meta["filename"],
        media_type=meta["mime"],
    )


@router.post("/api/v1/files", summary="Upload/store a file, returns /files/{id} link")
async def upload_file(file: UploadFile = File(...)) -> dict:
    data = await file.read()
    meta = put_file(data, file.filename or "file.bin", file.content_type)
    return {k: v for k, v in meta.items() if k != "path"}


@router.get("/api/v1/files", summary="List stored files (metadata only)")
def list_files_endpoint() -> list[dict]:
    return list_files()
