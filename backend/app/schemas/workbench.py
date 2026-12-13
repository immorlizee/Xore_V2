"""Workbench canvas contracts — versioned widget layout, edges, run progress."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import ORMModel, RunState, WidgetType

WIDGET_SCHEMA_VERSION = 1


class Bounds(ORMModel):
    x: float
    y: float
    width: float
    height: float


class Widget(ORMModel):
    """A canvas component. groupId enables group-move; schemaVersion per widget."""

    id: str
    type: WidgetType
    props: dict[str, Any] = Field(default_factory=dict)
    bounds: Bounds
    group_id: str | None = Field(default=None, alias="groupId")
    schema_version: int = Field(default=WIDGET_SCHEMA_VERSION, alias="schemaVersion")


class EdgeEndpoint(ORMModel):
    widget_id: str = Field(alias="widgetId")
    port: str = "default"


class EdgeBinding(ORMModel):
    """What an edge binds: a workflow input param, a result field, or run state."""

    kind: Literal["input", "result", "state"] = "input"
    field: str | None = None
    field_type: str | None = Field(default=None, alias="fieldType", description="validated field type at bind time")


class Edge(ORMModel):
    id: str
    from_: EdgeEndpoint = Field(alias="from")
    to: EdgeEndpoint = Field(alias="to")
    binding: EdgeBinding


class WorkbenchLayout(BaseModel):
    """Persisted canvas layout — versioned for migration."""

    # populate_by_name lets routers construct by field name while HTTP/JSON
    # keeps the camelCase alias (otherwise schemaVersion would be silently lost).
    model_config = ConfigDict(populate_by_name=True)

    schema_version: int = Field(default=WIDGET_SCHEMA_VERSION, alias="schemaVersion")
    widgets: list[Widget] = Field(default_factory=list)
    edges: list[Edge] = Field(default_factory=list)


class WorkbenchLayoutUpdate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    schema_version: int = Field(default=WIDGET_SCHEMA_VERSION, alias="schemaVersion")
    widgets: list[Widget]
    edges: list[Edge] = Field(default_factory=list)


class WorkflowPreview(ORMModel):
    """Payload for hover on a workflow button (unified preview endpoint)."""

    workflow_id: str = Field(alias="workflowId")
    name: str
    node_count: int = Field(alias="nodeCount")
    nodes: list[str] = Field(default_factory=list, description="ordered node-name summary")
    last_run_state: RunState | None = Field(default=None, alias="lastRunState")


class ProgressEvent(ORMModel):
    """WS /ws/run/{run_id}/progress payload."""

    run_id: str = Field(alias="runId")
    done: int
    total: int
    state: RunState
    last_node: str | None = Field(default=None, alias="lastNode")
    error: str | None = None
    message: str | None = None
