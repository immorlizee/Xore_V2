"""P3 DAG execution engine.

Design constraints implemented here:
- Workflows bind APIs by stable ID and resolve them at run time (v10 #4).
- ``$node`` context: ``{{$node.<node-id-or-name>.<field>}}`` reads a predecessor's
  parameters, generated extras or ``result``; there is no global parameter pool.
- ``overrides`` are injected into THIS run only — the workflow definition is
  never mutated (v10 #12).
- Subworkflows are executed recursively with cycle protection; their outputs
  become the calling node's result.
- Every node transition publishes a run_id-isolated progress snapshot; on
  failure the failing node's error replaces normal outputs (v10 #14).
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from collections import defaultdict, deque
from typing import Any

from app.api.dictionary import invoke_api
from app.core import store
from app.sandbox import execute_code
from app.schemas.common import RunState, utcnow
from app.schemas.workbench import ProgressEvent
from app.schemas.workflow import RunRecord, WorkflowDefinition, WorkflowNode
from app.services.runner.progress import progress_hub

_REF_RE = re.compile(r"\{\{\s*\$node\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_.-]+)\s*\}\}")
_FULL_REF_RE = re.compile(r"^\s*\{\{\s*\$node\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_.-]+)\s*\}\}\s*$")


class NodeExecutionError(RuntimeError):
    """Raised when a node cannot produce a result; message is surfaced to UI."""


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def topo_order(workflow: WorkflowDefinition) -> list[WorkflowNode]:
    """Stable Kahn topological order; raise on dangling edges or cycles."""
    by_id = {n.id: n for n in workflow.nodes}
    indegree = {n.id: 0 for n in workflow.nodes}
    adjacency: dict[str, list[str]] = defaultdict(list)
    for edge in workflow.edges:
        if edge.source not in by_id or edge.target not in by_id:
            raise ValueError(
                f"dangling edge {edge.id}: '{edge.source}' -> '{edge.target}'"
            )
        adjacency[edge.source].append(edge.target)
        indegree[edge.target] += 1

    queue = deque(n.id for n in workflow.nodes if indegree[n.id] == 0)
    ordered: list[str] = []
    while queue:
        node_id = queue.popleft()
        ordered.append(node_id)
        for target in adjacency[node_id]:
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
    if len(ordered) != len(by_id):
        raise ValueError("workflow contains a cycle; cannot build execution order")
    return [by_id[node_id] for node_id in ordered]


def _lookup_ref(
    key: str, path: str, contexts: dict[str, dict[str, Any]], workflow: WorkflowDefinition
) -> Any:
    node_ctx = contexts.get(key)
    if node_ctx is None:
        match = next((n for n in workflow.nodes if n.name == key), None)
        if match:
            node_ctx = contexts.get(match.id)
    if node_ctx is None:
        raise NodeExecutionError(f"unknown node reference '$node.{key}'")

    value: Any = node_ctx
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            raise NodeExecutionError(
                f"missing field '$node.{key}.{path}' (stopped at '{part}')"
            )
        value = value[part]
    return value


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(value)


def resolve_value(
    value: Any, contexts: dict[str, dict[str, Any]], workflow: WorkflowDefinition
) -> Any:
    """Resolve inline/native ``$node`` references recursively."""
    if isinstance(value, str):
        full = _FULL_REF_RE.match(value)
        if full:
            return _lookup_ref(full.group(1), full.group(2), contexts, workflow)
        return _REF_RE.sub(
            lambda m: _text(_lookup_ref(m.group(1), m.group(2), contexts, workflow)),
            value,
        )
    if isinstance(value, dict):
        return {k: resolve_value(v, contexts, workflow) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_value(item, contexts, workflow) for item in value]
    return value


def resolve_inputs(
    node: WorkflowNode,
    contexts: dict[str, dict[str, Any]],
    workflow: WorkflowDefinition,
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build this node's inputs, then apply per-run overrides by parameter name."""
    inputs: dict[str, Any] = {}
    for param in node.params:
        raw = param.ref if param.ref else param.value
        inputs[param.name] = resolve_value(raw, contexts, workflow)
    for key, value in (overrides or {}).items():
        if key in inputs:
            inputs[key] = value
    return inputs


def terminal_node_ids(workflow: WorkflowDefinition) -> list[str]:
    """Nodes with no outgoing edge — their results are the workflow outputs."""
    sources = {edge.source for edge in workflow.edges}
    return [n.id for n in workflow.nodes if n.id not in sources]


class WorkflowEngine:
    """Executes workflows in the application event loop.

    Sandbox calls are blocking child-process launches, so they are offloaded
    with ``asyncio.to_thread`` to keep WebSocket progress responsive.
    """

    def __init__(self) -> None:
        self._tasks: set[asyncio.Task] = set()

    def start(
        self,
        workflow: WorkflowDefinition,
        overrides: dict[str, Any] | None = None,
        triggered_by: str = "manual",
    ) -> tuple[str, asyncio.Task]:
        """Create a run record and schedule execution; return (run_id, task)."""
        run_id = _new_id("run")
        record = RunRecord(
            runId=run_id,
            workflowId=workflow.id,
            state=RunState.PENDING,
            total=len(workflow.nodes),
            triggeredBy=triggered_by,
            createdAt=utcnow(),
        )
        store.save_run(record)
        self._publish(record, "queued")
        task = asyncio.create_task(
            self.run(run_id, workflow, overrides or {}, triggered_by, set())
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return run_id, task

    @staticmethod
    def _publish(record: RunRecord, message: str | None = None) -> None:
        progress_hub.publish(
            ProgressEvent(
                runId=record.run_id,
                done=record.done,
                total=record.total,
                state=record.state,
                lastNode=record.last_node,
                error=record.error,
                message=message,
            )
        )

    async def run(
        self,
        run_id: str,
        workflow: WorkflowDefinition,
        overrides: dict[str, Any],
        triggered_by: str,
        ancestors: set[str],
    ) -> RunRecord:
        """Execute one workflow; the run record is the single source of truth."""
        record = store._runs.get(run_id)
        if record is None:
            record = RunRecord(
                runId=run_id,
                workflowId=workflow.id,
                state=RunState.PENDING,
                total=len(workflow.nodes),
                triggeredBy=triggered_by,
                createdAt=utcnow(),
            )
            store.save_run(record)

        record.state = RunState.RUNNING
        record.updated_at = utcnow()
        store.save_run(record)
        self._publish(record, "running")

        contexts: dict[str, dict[str, Any]] = {}
        try:
            ordered = topo_order(workflow)
        except ValueError as exc:
            return self._fail(record, str(exc), None)

        for node in ordered:
            record.last_node = node.name
            self._publish(record, f"节点 {node.name} 开始")
            try:
                inputs = resolve_inputs(node, contexts, workflow, overrides)
                result, extras = await self._dispatch(node, inputs, ancestors, workflow)
                contexts[node.id] = {
                    **inputs,
                    **extras,
                    "result": result,
                    "params": dict(inputs),
                    "outputs": {"result": result, **extras},
                }
            except Exception as exc:  # noqa: BLE001 - any node failure is surfaced
                message = str(exc) or exc.__class__.__name__
                return self._fail(record, f"[{node.name}] {message}", node.id)

            record.done += 1
            record.updated_at = utcnow()
            store.save_run(record)
            self._publish(record, f"节点 {node.name} 完成")

        outputs = {
            next((n.name for n in workflow.nodes if n.id == node_id), node_id): contexts[node_id]["result"]
            for node_id in terminal_node_ids(workflow)
            if node_id in contexts
        }
        record.state = RunState.SUCCESS
        record.result = {"outputs": outputs, "nodes": contexts}
        record.error = None
        record.updated_at = utcnow()
        store.save_run(record)
        self._publish(record, "success")
        return record

    def _fail(self, record: RunRecord, message: str, node_id: str | None) -> RunRecord:
        record.state = RunState.FAILED
        record.error = message
        record.failed_node_id = node_id
        # Failure replaces normal outputs so bound display widgets show the error.
        record.result = {
            "error": message,
            "lastNode": record.last_node,
            "outputs": {},
            "nodes": {},
        }
        record.updated_at = utcnow()
        store.save_run(record)
        self._publish(record, "failed")
        return record

    async def _dispatch(
        self,
        node: WorkflowNode,
        inputs: dict[str, Any],
        ancestors: set[str],
        workflow: WorkflowDefinition,
    ) -> tuple[Any, dict[str, Any]]:
        """Execute a single node by type. API resolution is always by current ID."""
        if node.type == "api":
            if not node.api_id:
                raise NodeExecutionError("api node has no apiId")
            invocation = await asyncio.to_thread(
                invoke_api, node.api_id, inputs
            )
            if not invocation.success:
                raise NodeExecutionError(invocation.error or "api invocation failed")
            return invocation.result, invocation.extras

        if node.type == "code":
            sandbox_run = await asyncio.to_thread(
                execute_code, node.code or "", inputs
            )
            if not sandbox_run.success:
                raise NodeExecutionError(sandbox_run.error or "sandbox execution failed")
            return sandbox_run.result, sandbox_run.extras

        if node.type == "timer":
            return (
                {
                    "firedAt": utcnow().isoformat(),
                    "expr": node.timer_expr,
                    "triggeredBy": "timer",
                },
                {},
            )

        if node.type == "subworkflow":
            child = await self._execute_subworkflow(node, inputs, ancestors | {workflow.id})
            # The calling node's result is the child's outputs; child node
            # contexts are kept as extras for traceability, not as the result.
            return child["outputs"], {"subworkflowNodes": child["nodes"]}

        if node.type == "builtin":
            from app.services.runner.builtin import run_builtin

            return await run_builtin(node.op, inputs)

        raise NodeExecutionError(f"unsupported node type '{node.type}'")

    async def _execute_subworkflow(
        self, node: WorkflowNode, inputs: dict[str, Any], ancestors: set[str]
    ) -> dict[str, Any]:
        if not node.ref_workflow_id:
            raise NodeExecutionError("subworkflow node has no refWorkflowId")
        child = store._workflows.get(node.ref_workflow_id)
        if not child:
            raise NodeExecutionError(f"subworkflow '{node.ref_workflow_id}' not found")
        if child.id in ancestors:
            raise NodeExecutionError(
                f"subworkflow cycle detected: {' -> '.join(sorted(ancestors))} -> {child.id}"
            )

        contexts: dict[str, dict[str, Any]] = {}
        for child_node in topo_order(child):
            child_inputs = resolve_inputs(child_node, contexts, child, inputs)
            result, extras = await self._dispatch(
                child_node, child_inputs, ancestors | {child.id}, child
            )
            contexts[child_node.id] = {
                **child_inputs,
                **extras,
                "result": result,
                "params": dict(child_inputs),
                "outputs": {"result": result, **extras},
            }
        outputs = {
            next((n.name for n in child.nodes if n.id == node_id), node_id): contexts[node_id]["result"]
            for node_id in terminal_node_ids(child)
            if node_id in contexts
        }
        return {"outputs": outputs, "nodes": contexts}


engine = WorkflowEngine()
