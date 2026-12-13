"""Workflow CRUD, execution trigger, run records, hover preview (P3).

Execution is real: the DAG engine runs in the app event loop and publishes
progress per run_id. ``overrides`` are injected for one run only and are never
written back to the stored workflow definition (v10 #12).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException

from app.core import store
from app.schemas.common import PublishStatus
from app.schemas.common import RunState, utcnow
from app.schemas.workbench import WorkflowPreview
from app.schemas.workflow import (
    ExecuteRequest,
    ExecuteResponse,
    RunRecord,
    ScheduleCreate,
    ScheduleInfo,
    SubWorkflowCreate,
    WorkflowCreate,
    WorkflowDefinition,
    WorkflowNode,
    WorkflowUpdate,
)
from app.services.runner import engine, scheduler

router = APIRouter(prefix="/api/v1/workflows", tags=["workflows"])
runs_router = APIRouter(prefix="/api/v1/runs", tags=["runs"])


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _check_node_bindings(nodes: list[WorkflowNode] | None) -> None:
    """Server-side re-check of the node dictionary gray-out rule (v10 #8)."""
    for node in nodes or []:
        is_dict = isinstance(node, dict)
        node_type = node.get("type") if is_dict else node.type
        if node_type != "api":
            continue
        node_name = node.get("name", "") if is_dict else node.name
        api_id = node.get("apiId") or node.get("api_id") or "" if is_dict else node.api_id or ""
        api = store._apis.get(api_id)
        if not api:
            raise HTTPException(409, f"node '{node_name}' binds a missing API")
        if api.status != PublishStatus.PUBLISHED:
            raise HTTPException(
                409, f"node '{node_name}' binds unpublished api '{api.slug}'"
            )


@router.get("", response_model=list[WorkflowDefinition], summary="List workflows")
def list_workflows() -> list[WorkflowDefinition]:
    return list(store._workflows.values())


@router.post("", response_model=WorkflowDefinition, status_code=201, summary="Create workflow")
def create_workflow(payload: WorkflowCreate) -> WorkflowDefinition:
    wf = WorkflowDefinition(
        id=_new_id("wf"),
        name=payload.name,
        description=payload.description,
        parent_workflow_id=payload.parent_workflow_id,
        created_at=utcnow(),
    )
    store.save_workflow(wf)
    return wf


@router.get("/{workflow_id}", response_model=WorkflowDefinition, summary="Get workflow")
def get_workflow(workflow_id: str) -> WorkflowDefinition:
    wf = store._workflows.get(workflow_id)
    if not wf:
        raise HTTPException(404, "workflow not found")
    return wf


@router.put("/{workflow_id}", response_model=WorkflowDefinition, summary="Update workflow definition")
def update_workflow(workflow_id: str, payload: WorkflowUpdate) -> WorkflowDefinition:
    wf = store._workflows.get(workflow_id)
    if not wf:
        raise HTTPException(404, "workflow not found")
    data = payload.model_dump(exclude_unset=True)
    if "nodes" in data:
        _check_node_bindings(data["nodes"])
    for key, value in data.items():
        if key == "nodes" and value is not None:
            value = [WorkflowNode.model_validate(node) for node in value]
        elif key == "edges" and value is not None:
            from app.schemas.workflow import WorkflowEdge

            value = [WorkflowEdge.model_validate(edge) for edge in value]
        setattr(wf, key, value)
    wf.updated_at = utcnow()
    store.save_workflow(wf)
    return wf


@router.delete("/{workflow_id}", summary="Delete workflow")
def delete_workflow(workflow_id: str) -> dict:
    if workflow_id not in store._workflows:
        raise HTTPException(404, "workflow not found")
    scheduler.stop(workflow_id)
    store.delete_workflow(workflow_id)
    return {"deleted": workflow_id}


@router.post(
    "/{workflow_id}/subworkflows",
    status_code=201,
    summary="Create a child workflow and insert its reference node",
)
def create_subworkflow(workflow_id: str, payload: SubWorkflowCreate) -> dict:
    """v10 #9: save next to the parent (parent_workflow_id) and wire the node now."""
    parent = store._workflows.get(workflow_id)
    if not parent:
        raise HTTPException(404, "workflow not found")
    child = WorkflowDefinition(
        id=_new_id("wf"),
        name=payload.name,
        description=payload.description,
        parent_workflow_id=parent.id,
        created_at=utcnow(),
    )
    store.save_workflow(child)
    node = WorkflowNode(
        id=_new_id("node"),
        type="subworkflow",
        name=payload.name,
        ref_workflow_id=child.id,
        position=payload.position,
    )
    parent.nodes.append(node)
    parent.updated_at = utcnow()
    store.save_workflow(parent)
    return {
        "parentWorkflowId": parent.id,
        "childWorkflowId": child.id,
        "nodeId": node.id,
        "node": node.model_dump(mode="json", by_alias=True),
    }


@router.get("/{workflow_id}/preview", response_model=WorkflowPreview, summary="Hover preview")
def preview_workflow(workflow_id: str) -> WorkflowPreview:
    wf = store._workflows.get(workflow_id)
    if not wf:
        raise HTTPException(404, "workflow not found")
    last = [r for r in store._runs.values() if r.workflow_id == workflow_id]
    last.sort(key=lambda r: (r.created_at is not None, r.created_at or r.run_id))
    return WorkflowPreview(
        workflowId=wf.id,
        name=wf.name,
        nodeCount=len(wf.nodes),
        nodes=[n.name for n in wf.nodes],
        lastRunState=last[-1].state if last else None,
    )


@router.post("/{workflow_id}/execute", response_model=ExecuteResponse, summary="Trigger a run")
async def execute_workflow(
    workflow_id: str, payload: ExecuteRequest, wait: bool = False
) -> ExecuteResponse:
    """Start a DAG run. ``wait=True`` is a convenience for tests/CLI only."""
    wf = store._workflows.get(workflow_id)
    if not wf:
        raise HTTPException(404, "workflow not found")
    if not wf.enabled:
        raise HTTPException(409, "workflow is disabled")
    run_id, task = engine.start(wf, payload.overrides, payload.triggered_by)
    if wait:
        await task
    record = store._runs[run_id]
    return ExecuteResponse(runId=run_id, state=record.state, workflowId=workflow_id)


@router.get("/{workflow_id}/runs", response_model=list[RunRecord], summary="Run history")
def list_runs(workflow_id: str) -> list[RunRecord]:
    return [r for r in store._runs.values() if r.workflow_id == workflow_id]


# ---- timer trigger ----

@router.get("/{workflow_id}/schedule", response_model=ScheduleInfo | None, summary="Get schedule")
def get_schedule(workflow_id: str) -> ScheduleInfo | None:
    if workflow_id not in store._workflows:
        raise HTTPException(404, "workflow not found")
    return scheduler.info(workflow_id)


@router.put("/{workflow_id}/schedule", response_model=ScheduleInfo, summary="Configure timer trigger")
async def put_schedule(workflow_id: str, payload: ScheduleCreate) -> ScheduleInfo:
    if workflow_id not in store._workflows:
        raise HTTPException(404, "workflow not found")
    return scheduler.configure(workflow_id, payload.interval_seconds, payload.enabled)


@router.delete("/{workflow_id}/schedule", summary="Remove timer trigger")
def delete_schedule(workflow_id: str) -> dict:
    return {"stopped": scheduler.stop(workflow_id)}


@runs_router.get("/{run_id}", response_model=RunRecord, summary="Get run result / failure")
def get_run(run_id: str) -> RunRecord:
    record = store._runs.get(run_id)
    if not record:
        raise HTTPException(404, "run not found")
    return record


@runs_router.get("/{run_id}/progress", response_model=RunRecord | None, summary="Current progress snapshot")
def get_run_progress(run_id: str) -> RunRecord | None:
    return store._runs.get(run_id)


__all__ = ["router", "runs_router", "RunState"]
