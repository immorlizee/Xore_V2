"""Workbench canvas layout persistence (versioned widget model + edges).

P5: layout is written through to disk, so widgets/edges survive a backend
restart. Reading applies a schema-version migration (v10 #7) and refuses
layouts produced by a newer schema version instead of silently dropping data.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.core import store
from app.schemas.workbench import WIDGET_SCHEMA_VERSION, WorkbenchLayout, WorkbenchLayoutUpdate

router = APIRouter(prefix="/api/v1/workbench", tags=["workbench"])


def migrate(layout: WorkbenchLayout) -> WorkbenchLayout:
    """Upgrade older layout versions in place; never downgrade a newer one."""
    if layout.schema_version > WIDGET_SCHEMA_VERSION:
        raise HTTPException(
            409,
            f"layout schemaVersion {layout.schema_version} is newer than "
            f"supported {WIDGET_SCHEMA_VERSION}",
        )
    if layout.schema_version < WIDGET_SCHEMA_VERSION:
        # v0 -> v1: widgets gain an explicit per-widget schemaVersion.
        for widget in layout.widgets:
            widget.schema_version = WIDGET_SCHEMA_VERSION
        layout.schema_version = WIDGET_SCHEMA_VERSION
    return layout


@router.get("/layout", response_model=WorkbenchLayout, summary="Get workbench layout")
def get_layout() -> WorkbenchLayout:
    return migrate(store._workbench_layout)


@router.put("/layout", response_model=WorkbenchLayout, summary="Save workbench layout")
def put_layout(payload: WorkbenchLayoutUpdate) -> WorkbenchLayout:
    layout = WorkbenchLayout(
        schema_version=payload.schema_version,
        widgets=payload.widgets,
        edges=payload.edges,
    )
    return store.save_layout(migrate(layout))
