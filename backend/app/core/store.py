"""Application stores.

P0: pure in-memory dicts.
P1: code modules persisted to disk via ``persistence.JsonCollection``.
P2: dynamic APIs + groups + API version snapshots persisted to disk.
P3: workflow definitions and run records persisted to disk.
P5: versioned workbench layout persisted as a single JSON document.

Routers depend on these module-level dicts/functions, not on storage details.
The in-memory dicts are mirrors hydrated from disk at startup and written
through on every mutation.
"""

from __future__ import annotations

from app.core.persistence import (
    _apis_collection,
    _api_versions_collection,
    _groups_collection,
    _layout_document,
    _modules_collection,
    _runs_collection,
    _workflows_collection,
)
from app.schemas.api_dictionary import ApiGroup, CodeModule, DynamicApi
from app.schemas.workbench import WorkbenchLayout
from app.schemas.workflow import RunRecord, WorkflowDefinition

# Workflows (P3 — in-memory)
_workflows: dict[str, WorkflowDefinition] = {}
_runs: dict[str, RunRecord] = {}

# Middleware registry (P2 — disk-backed, mirrored in memory)
_apis: dict[str, DynamicApi] = {}
_api_slugs: dict[str, str] = {}  # slug -> id (slug uniqueness guard)
_groups: dict[str, ApiGroup] = {}

# Code modules (P1 — disk-backed, mirrored in memory)
_modules: dict[str, CodeModule] = {}

# Workbench
_workbench_layout: WorkbenchLayout = WorkbenchLayout()


def load_all() -> None:
    """Hydrate all persisted mirrors from disk. Called at app startup."""
    global _workbench_layout
    _modules_collection.load_into(CodeModule, _modules)
    _groups_collection.load_into(ApiGroup, _groups)
    _apis_collection.load_into(DynamicApi, _apis)
    _workflows_collection.load_into(WorkflowDefinition, _workflows)
    _runs.clear()
    for row in _runs_collection.all():
        try:
            record = RunRecord.model_validate(row)
            _runs[record.run_id] = record
        except Exception:
            continue
    _api_slugs.clear()
    for api in _apis.values():
        _api_slugs[api.slug] = api.id

    row = _layout_document.get()
    if row:
        try:
            _workbench_layout = WorkbenchLayout.model_validate(row)
        except Exception:
            # Corrupt/foreign layout must not break startup; fall back to empty.
            _workbench_layout = WorkbenchLayout()
    else:
        _workbench_layout = WorkbenchLayout()


# ---- workbench layout (P5) ----
def save_layout(layout: WorkbenchLayout) -> WorkbenchLayout:
    """Write-through the versioned layout so a restart keeps widgets + edges."""
    global _workbench_layout
    _workbench_layout = layout
    _layout_document.put(layout.model_dump(mode="json", by_alias=True))
    return layout


# ---- workflows and runs (P3) ----
def save_workflow(workflow: WorkflowDefinition) -> None:
    _workflows[workflow.id] = workflow
    row = workflow.model_dump(mode="json", by_alias=True)
    if _workflows_collection.get(workflow.id):
        _workflows_collection.update(workflow.id, row)
    else:
        _workflows_collection.insert(row)


def delete_workflow(workflow_id: str) -> bool:
    _workflows.pop(workflow_id, None)
    return _workflows_collection.delete(workflow_id)


def save_run(record: RunRecord) -> None:
    _runs[record.run_id] = record
    row = record.model_dump(mode="json", by_alias=True)
    row["id"] = record.run_id  # JsonCollection keys on `id`; run_id is the alias
    if _runs_collection.get(record.run_id):
        _runs_collection.update(record.run_id, row)
    else:
        _runs_collection.insert(row)


# ---- code modules ----
def save_module(module: CodeModule) -> None:
    _modules[module.id] = module
    row = module.model_dump(mode="json", by_alias=True)
    if _modules_collection.get(module.id):
        _modules_collection.update(module.id, row)
    else:
        _modules_collection.insert(row)


def delete_module(module_id: str) -> bool:
    removed = _modules_collection.delete(module_id)
    _modules.pop(module_id, None)
    return removed


def bump_reuse(module_id: str) -> None:
    module = _modules.get(module_id)
    if module:
        module.reuse_count += 1
        _modules_collection.update(module_id, {"reuse_count": module.reuse_count})


# ---- groups ----
def save_group(group: ApiGroup) -> None:
    _groups[group.id] = group
    row = group.model_dump(mode="json", by_alias=True)
    if _groups_collection.get(group.id):
        _groups_collection.update(group.id, row)
    else:
        _groups_collection.insert(row)


def delete_group(group_id: str) -> bool:
    removed = _groups_collection.delete(group_id)
    _groups.pop(group_id, None)
    return removed


# ---- dynamic APIs ----
def save_api(api: DynamicApi) -> None:
    _apis[api.id] = api
    _api_slugs[api.slug] = api.id
    row = api.model_dump(mode="json", by_alias=True)
    if _apis_collection.get(api.id):
        _apis_collection.update(api.id, row)
    else:
        _apis_collection.insert(row)


def delete_api(api_id: str) -> bool:
    api = _apis.get(api_id)
    if not api:
        return False
    _api_slugs.pop(api.slug, None)
    _apis_collection.delete(api_id)
    _apis.pop(api_id, None)
    return True


# ---- API version snapshots (rollback support) ----
def snapshot_api(api: DynamicApi) -> None:
    """Store an immutable snapshot of an API version."""
    row = api.model_dump(mode="json", by_alias=True)
    row["id"] = f"{api.id}_v{api.version}"
    row["api_id"] = api.id
    if _api_versions_collection.get(row["id"]):
        _api_versions_collection.update(row["id"], row)
    else:
        _api_versions_collection.insert(row)


def list_api_versions(api_id: str) -> list[dict]:
    return [v for v in _api_versions_collection.all() if v.get("api_id") == api_id]


def reset_all() -> None:
    """Test/startup helper — clears in-memory state only (does not wipe disk)."""
    _workflows.clear()
    _runs.clear()
    _apis.clear()
    _api_slugs.clear()
    _groups.clear()
    _modules.clear()
    global _workbench_layout
    _workbench_layout = WorkbenchLayout()
    _layout_document.clear()
