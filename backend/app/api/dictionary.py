"""API dictionary + group CRUD + dynamic invoke entry (middleware layer).

P0: in-memory CRUD with real validation (slug uniqueness, group single-direction
attribution). Invoke is a stub that will resolve code modules + sandbox in P2/P3.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException

from app.core import store
from app.sandbox import (
    ValidationError,
    execute_code,
    extract_schema,
    validate_payload,
)
from app.schemas.api_dictionary import (
    ApiGroup,
    ApiGroupCreate,
    ApiSchema,
    ApiVersionInfo,
    CodeModule,
    CodeModuleCreate,
    CodeModuleUpdate,
    DynamicApi,
    DynamicApiCreate,
    DynamicApiUpdate,
    InvokeRequest,
    InvokeResult,
    ModuleExecuteRequest,
    ModuleExecuteResult,
)

router = APIRouter(prefix="/api/v1", tags=["api-dictionary"])
# Unified invoke entry is deliberately UNDERIVED — no /api/v1 prefix (v10 contract)
invoke_router = APIRouter(tags=["dynamic-invoke"])


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def invoke_api(
    api_id: str,
    inputs: dict[str, Any] | None = None,
    *,
    timeout: float = 10.0,
    memory_mb: int = 256,
) -> InvokeResult:
    """Resolve API -> module -> sandbox with bidirectional schema validation.

    Kept as a plain function (not an HTTP handler) so the P3 DAG engine can
    resolve dynamic APIs by ID in real time without self-calling the gateway.
    """
    from app.schemas.common import PublishStatus

    api = store._apis.get(api_id)
    if not api:
        raise LookupError(f"api '{api_id}' not found")
    if api.status == PublishStatus.DISABLED:
        raise PermissionError(f"api '{api.slug}' is disabled")
    module = store._modules.get(api.module_id)
    if not module:
        raise LookupError(f"bound code module '{api.module_id}' not found")

    # Effective schema: API-level (form override) wins, else module declaration.
    effective_schema = api.schema_ or module.declared_schema
    if isinstance(effective_schema, dict):
        effective_schema = ApiSchema(**effective_schema)

    # Input validation (inbound)
    try:
        checked_inputs = validate_payload(inputs or {}, effective_schema, direction="input")
    except ValidationError as exc:
        return InvokeResult(
            apiId=api_id,
            slug=api.slug,
            version=api.version,
            success=False,
            error=f"input validation failed: {exc}",
            validation={"direction": "input", "valid": False},
        )

    run = execute_code(
        code=module.code,
        inputs=checked_inputs,
        timeout=timeout,
        memory_mb=memory_mb,
    )

    validation_info: dict[str, Any] = {"direction": "output", "valid": True}
    output_ok = run.success
    if run.success:
        # Output validation (outbound): validate the `result` value against outputs.
        try:
            if effective_schema and effective_schema.outputs:
                out_payload = {"result": run.result}
                if run.extras:
                    out_payload.update(run.extras)
                validate_payload(out_payload, effective_schema, direction="output")
        except ValidationError as exc:
            output_ok = False
            validation_info = {"direction": "output", "valid": False}
            run.error = f"output validation failed: {exc}"

    return InvokeResult(
        apiId=api_id,
        slug=api.slug,
        version=api.version,
        success=output_ok,
        result=run.result,
        extras=run.extras,
        logs=run.logs,
        error=run.error,
        durationMs=run.duration_ms,
        timedOut=run.timed_out,
        limitsApplied=run.limits_applied,
        validation=validation_info,
    )


@invoke_router.post("/invoke/{api_id}", response_model=InvokeResult, summary="Invoke a dynamic API")
def invoke(api_id: str, request: InvokeRequest) -> InvokeResult:
    """HTTP adapter for the unified dynamic invoke entry."""
    from fastapi import HTTPException

    try:
        return invoke_api(
            api_id,
            request.inputs,
            timeout=request.timeout,
            memory_mb=request.memory_mb,
        )
    except (LookupError, PermissionError) as exc:
        raise HTTPException(404 if isinstance(exc, LookupError) else 403, str(exc)) from exc


# ---------- groups ----------

@router.get("/api-groups", response_model=list[ApiGroup], summary="List attribution groups")
def list_groups() -> list[ApiGroup]:
    return list(store._groups.values())


@router.post("/api-groups", response_model=ApiGroup, status_code=201, summary="Create group")
def create_group(payload: ApiGroupCreate) -> ApiGroup:
    group = ApiGroup(id=_new_id("grp"), name=payload.name, description=payload.description)
    store.save_group(group)
    return group


@router.put("/api-groups/{group_id}", response_model=ApiGroup, summary="Update group")
def update_group(group_id: str, payload: ApiGroupCreate) -> ApiGroup:
    group = store._groups.get(group_id)
    if not group:
        raise HTTPException(404, "group not found")
    group.name = payload.name
    group.description = payload.description
    store.save_group(group)
    return group


@router.delete("/api-groups/{group_id}", summary="Delete group (APIs => ungrouped)")
def delete_group(group_id: str) -> dict:
    if group_id not in store._groups:
        raise HTTPException(404, "group not found")
    store.delete_group(group_id)
    # Single-direction attribution: APIs become ungrouped, NOT deleted (v10 constraint 10)
    for api in store._apis.values():
        if api.group_id == group_id:
            api.group_id = None
            store.save_api(api)
    return {"deleted": group_id, "apis_set_ungrouped": True}


# ---------- dynamic APIs ----------

@router.get("/api-dictionary", response_model=list[DynamicApi], summary="List dynamic APIs")
def list_apis() -> list[DynamicApi]:
    return list(store._apis.values())


@router.get("/api-dictionary/{api_id}", response_model=DynamicApi, summary="Get API by id")
def get_api(api_id: str) -> DynamicApi:
    api = store._apis.get(api_id)
    if not api:
        raise HTTPException(404, "api not found")
    return api


@router.post("/api-dictionary", response_model=DynamicApi, status_code=201, summary="Create API")
def create_api(payload: DynamicApiCreate) -> DynamicApi:
    if payload.slug in store._api_slugs:
        raise HTTPException(409, f"slug '{payload.slug}' already exists")
    if payload.group_id and payload.group_id not in store._groups:
        raise HTTPException(400, "group not found")
    if payload.module_id not in store._modules:
        raise HTTPException(400, "code module not found")
    api = DynamicApi(
        id=_new_id("api"),
        name=payload.name,
        slug=payload.slug,
        group_id=payload.group_id,
        module_id=payload.module_id,
        schema_=payload.schema_ or ApiSchema(),
        description=payload.description,
    )
    store.save_api(api)
    store.snapshot_api(api)  # v1 baseline for rollback
    store.bump_reuse(payload.module_id)
    return api


@router.put("/api-dictionary/{api_id}", response_model=DynamicApi, summary="Update API")
def update_api(api_id: str, payload: DynamicApiUpdate) -> DynamicApi:
    api = store._apis.get(api_id)
    if not api:
        raise HTTPException(404, "api not found")
    data = payload.model_dump(exclude_unset=True, by_alias=False)
    if "slug" in data and data["slug"] != api.slug:
        if data["slug"] in store._api_slugs and store._api_slugs[data["slug"]] != api_id:
            raise HTTPException(409, "slug already exists")
    if "group_id" in data and data["group_id"] and data["group_id"] not in store._groups:
        raise HTTPException(400, "group not found")
    if "module_id" in data and data["module_id"] not in store._modules:
        raise HTTPException(400, "code module not found")

    # Rollback safety: keep an immutable snapshot of the current version before mutating.
    store.snapshot_api(api)

    old_slug = api.slug
    for key, value in data.items():
        attr = "schema_" if key == "schema" else key
        if attr == "schema_" and isinstance(value, dict):
            value = ApiSchema(**value)
        if hasattr(api, attr):
            setattr(api, attr, value)
    api.version += 1
    # Rebuild the slug index rather than patching it, avoiding stale keys.
    store._api_slugs.pop(old_slug, None)
    store.save_api(api)
    # Snapshot the new version too, so rollback can target it.
    store.snapshot_api(api)
    return api


@router.get("/api-dictionary/{api_id}/versions", response_model=list[ApiVersionInfo], summary="List API versions")
def list_api_versions(api_id: str) -> list[ApiVersionInfo]:
    if api_id not in store._apis:
        raise HTTPException(404, "api not found")
    rows = store.list_api_versions(api_id)
    rows.sort(key=lambda r: r.get("version", 0))
    return [
        ApiVersionInfo(
            apiId=api_id,
            version=r.get("version", 1),
            createdAt=r.get("updated_at") or r.get("created_at"),
            schema_=ApiSchema(**(r.get("schema") or {})),
        )
        for r in rows
    ]


@router.post("/api-dictionary/{api_id}/rollback", response_model=DynamicApi, summary="Rollback API to a prior version")
def rollback_api(api_id: str, version: int) -> DynamicApi:
    api = store._apis.get(api_id)
    if not api:
        raise HTTPException(404, "api not found")
    target = next(
        (r for r in store.list_api_versions(api_id) if r.get("version") == version),
        None,
    )
    if not target:
        raise HTTPException(404, f"version {version} not found")
    # Apply snapshot fields (schema/slug/name/group/module) then bump version for audit.
    api.name = target.get("name", api.name)
    api.slug = target.get("slug", api.slug)
    api.group_id = target.get("group_id", api.group_id)
    api.module_id = target.get("module_id", api.module_id)
    api.schema_ = ApiSchema(**(target.get("schema") or {}))
    api.version += 1
    store._api_slugs = {a.slug: a.id for a in store._apis.values() if a.id != api_id}
    store.save_api(api)
    store.snapshot_api(api)
    return api


@router.delete("/api-dictionary/{api_id}", summary="Delete API")
def delete_api(api_id: str) -> dict:
    if not store.delete_api(api_id):
        raise HTTPException(404, "api not found")
    return {"deleted": api_id}


# ---------- code modules ----------

@router.get("/code-modules", response_model=list[CodeModule], summary="List code modules")
def list_modules() -> list[CodeModule]:
    return list(store._modules.values())


@router.get("/code-modules/{module_id}", response_model=CodeModule, summary="Get code module")
def get_module(module_id: str) -> CodeModule:
    module = store._modules.get(module_id)
    if not module:
        raise HTTPException(404, "code module not found")
    return module


@router.post("/code-modules", response_model=CodeModule, status_code=201, summary="Create code module")
def create_module(payload: CodeModuleCreate) -> CodeModule:
    # Code-first schema extraction: explicit declaration wins; otherwise parse code.
    declared = payload.declared_schema
    if declared is None:
        extracted = extract_schema(payload.code)
        declared = ApiSchema(**extracted)
    module = CodeModule(
        id=_new_id("mod"),
        name=payload.name,
        code=payload.code,
        declared_schema=declared,
        description=payload.description,
    )
    store.save_module(module)
    return module


@router.put("/code-modules/{module_id}", response_model=CodeModule, summary="Update code module")
def update_module(module_id: str, payload: CodeModuleUpdate) -> CodeModule:
    module = store._modules.get(module_id)
    if not module:
        raise HTTPException(404, "code module not found")
    data = payload.model_dump(exclude_unset=True, by_alias=False)
    for key, value in data.items():
        attr = "declared_schema" if key == "declared_schema" else key
        if hasattr(module, attr):
            setattr(module, attr, value)
    # Re-extract schema when code changed and no explicit schema supplied.
    if "code" in data and "declared_schema" not in data:
        module.declared_schema = ApiSchema(**extract_schema(module.code))
    store.save_module(module)
    return module


@router.delete("/code-modules/{module_id}", summary="Delete code module")
def delete_module(module_id: str) -> dict:
    if module_id not in store._modules:
        raise HTTPException(404, "code module not found")
    # Guard: a module bound to any API cannot be deleted.
    bound = [a.id for a in store._apis.values() if a.module_id == module_id]
    if bound:
        raise HTTPException(409, f"module is bound by APIs: {', '.join(bound)}")
    store.delete_module(module_id)
    return {"deleted": module_id}


@router.post(
    "/code-modules/{module_id}/execute",
    response_model=ModuleExecuteResult,
    summary="Execute a code module in the sandbox",
)
def execute_module(module_id: str, payload: ModuleExecuteRequest) -> ModuleExecuteResult:
    module = store._modules.get(module_id)
    if not module:
        raise HTTPException(404, "code module not found")
    result = execute_code(
        code=module.code,
        inputs=payload.inputs,
        timeout=payload.timeout,
        memory_mb=payload.memory_mb,
    )
    return ModuleExecuteResult(module_id=module_id, **result.to_dict())
