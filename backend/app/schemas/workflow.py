"""Workflow definition, DAG node, execution and overrides contracts."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel, RunState, TimestampMixin


class NodeParam(ORMModel):
    """A node's own parameter: value may be literal or a {{$node.X.p}} reference."""

    name: str
    value: Any | None = None
    ref: str | None = Field(default=None, description="e.g. {{$node.A.p1}}")


class WorkflowNode(ORMModel):
    id: str
    type: str = Field(description="api | code | timer | subworkflow | builtin")
    name: str
    # builtin node selects a n8n-style core operation implemented in the runner
    op: str | None = None
    # api node binds this; code node embeds code; subworkflow node references workflow_id
    api_id: str | None = Field(default=None, alias="apiId")
    code: str | None = None
    ref_workflow_id: str | None = Field(default=None, alias="refWorkflowId")
    timer_expr: str | None = Field(default=None, alias="timerExpr")
    params: list[NodeParam] = Field(default_factory=list)
    position: dict[str, float] = Field(default_factory=lambda: {"x": 0, "y": 0})


class WorkflowEdge(ORMModel):
    id: str
    source: str
    target: str
    source_handle: str | None = Field(default=None, alias="sourceHandle")
    target_handle: str | None = Field(default=None, alias="targetHandle")


class WorkflowDefinition(ORMModel, TimestampMixin):
    id: str
    name: str
    description: str | None = None
    nodes: list[WorkflowNode] = Field(default_factory=list)
    edges: list[WorkflowEdge] = Field(default_factory=list)
    parent_workflow_id: str | None = Field(default=None, alias="parentWorkflowId")
    enabled: bool = True


class WorkflowCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    description: str | None = None
    parent_workflow_id: str | None = Field(default=None, alias="parentWorkflowId")


class WorkflowUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    nodes: list[WorkflowNode] | None = None
    edges: list[WorkflowEdge] | None = None
    enabled: bool | None = None


class ExecuteRequest(BaseModel):
    """Trigger a run. overrides are injected for THIS run only, never persisted (v10)."""

    overrides: dict[str, Any] = Field(default_factory=dict)
    triggered_by: str = Field(default="manual", alias="triggeredBy")


class ExecuteResponse(ORMModel):
    run_id: str = Field(alias="runId")
    state: RunState
    workflow_id: str = Field(alias="workflowId")


class RunRecord(ORMModel, TimestampMixin):
    run_id: str = Field(alias="runId")
    workflow_id: str = Field(alias="workflowId")
    state: RunState
    done: int = 0
    total: int = 0
    last_node: str | None = Field(default=None, alias="lastNode")
    failed_node_id: str | None = Field(default=None, alias="failedNodeId")
    triggered_by: str = Field(default="manual", alias="triggeredBy")
    result: dict[str, Any] | None = None
    error: str | None = None


class SubWorkflowCreate(BaseModel):
    """Create a child workflow and immediately insert a reference node (v10 #9)."""

    name: str = Field(..., min_length=1, max_length=128)
    description: str | None = None
    position: dict[str, float] = Field(default_factory=lambda: {"x": 0, "y": 0})


class ScheduleCreate(BaseModel):
    """Minimal timer trigger: run a workflow every N seconds."""

    interval_seconds: float = Field(default=30.0, ge=1.0, le=86400.0, alias="intervalSeconds")
    enabled: bool = True


class ScheduleInfo(ORMModel):
    workflow_id: str = Field(alias="workflowId")
    interval_seconds: float = Field(alias="intervalSeconds")
    enabled: bool = True
