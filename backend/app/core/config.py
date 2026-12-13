"""Application configuration (env-driven, sensible local defaults)."""

from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent
FRONTEND_DIST = PROJECT_ROOT / "desktop" / "frontend" / "dist"


class Settings:
    app_name: str = "Xore_V2"
    app_version: str = "0.1.0"
    api_prefix: str = "/api/v1"
    host: str = os.getenv("XORE_HOST", "127.0.0.1")
    port: int = int(os.getenv("XORE_PORT", "8000"))
    frontend_dist: Path = Path(os.getenv("XORE_FRONTEND_DIST", str(FRONTEND_DIST)))
    cors_origins: list[str] = ["*"]


settings = Settings()
