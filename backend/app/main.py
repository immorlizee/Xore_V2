"""Xore_V2 application entry point.

Backend + middleware run in the SAME FastAPI process, distinguished by Router
prefixes. Front-end dist is served as SPA fallback when present (Electron / browser).
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import deck_state, dictionary, files, mirror, system, workbench, workflow, ws
from app.core import seed, store
from app.core.config import settings


def create_app(frontend_dist: Path | None = None) -> FastAPI:
    # P1/P2: hydrate persisted entities (modules/APIs/groups) before serving.
    store.load_all()
    # P2: seed the screen-mirror API via the standard dynamic-API flow (idempotent).
    seed.seed_mirror_api()

    app = FastAPI(
        title="Xore_V2 Backend + Middleware",
        version=settings.app_version,
        description="Visual workflow orchestration platform",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ---- routers (backend + middleware, same process) ----
    app.include_router(system.router)
    app.include_router(dictionary.router)
    app.include_router(dictionary.invoke_router)
    app.include_router(workflow.router)
    app.include_router(workflow.runs_router)
    app.include_router(workbench.router)
    app.include_router(deck_state.router)
    app.include_router(files.router)
    app.include_router(mirror.router)
    app.include_router(ws.router)

    # ---- Middleware Web admin page (independent browser page, P2) ----
    admin_html = Path(__file__).resolve().parent / "static" / "admin.html"

    @app.get("/admin", include_in_schema=False)
    def admin_page():
        return FileResponse(admin_html)

    # ---- SPA fallback (only if built dist exists) ----
    dist = Path(frontend_dist) if frontend_dist else settings.frontend_dist
    index = dist / "index.html"
    if index.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str):
            return FileResponse(index)
    else:
        @app.get("/", include_in_schema=False)
        def root_placeholder():
            return JSONResponse(
                {
                    "app": settings.app_name,
                    "status": "backend up; frontend dist not built yet",
                    "hint": "npm run build in desktop/frontend, or open http://127.0.0.1:5173 in dev",
                }
            )

    return app


app = create_app()
