"""API dictionary, dynamic module, group, and schema-field contracts."""

from __future__ import annotations

from typing import Any

from pydantic import Field, field_validator

from app.schemas.common import FieldType, ORMModel, PublishStatus, TimestampMixin
from app.schemas.common import utcnow

SLUG_PATTERN = r"^[a-z][a-z0-9_]{1,63}$"


class SchemaField(ORMModel):
    """A single input/output field in an API's schema (bidirectional definition)."""

    name: str = Field(..., min_length=1, max_length=128)
    type: FieldType
    required: bool = False
    description: str | None = None
    default: Any | None = None
    # v10: images are url strings, never binary
    format: str | None = Field(default=None, description="e.g. 'uri' for image/url fields")


class ApiSchema(ORMModel):
    """Input and output schema of a dynamic API."""

    inputs: list[SchemaField] = Field(default_factory=list)
    outputs: list[SchemaField] = Field(default_factory=list)


class ApiGroup(ORMModel, TimestampMixin):
    """Attribution group — display only; does NOT maintain children."""

    id: str
    name: str = Field(..., min_length=1, max_length=64)
    description: str | None = None
    # NO children list by design (v10 constraint 10): group_id lives on the API.


class ApiGroupCreate(ORMModel):
    name: str = Field(..., min_length=1, max_length=64)
    description: str | None = None


class DynamicApi(ORMModel, TimestampMixin):
    """A dynamic API entry in the dictionary — the unit front-end binds nodes to."""

    id: str
    name: str
    slug: str
    group_id: str | None = None  # single-direction attribution; None => "未分组"
    module_id: str  # bound code module
    schema_: ApiSchema = Field(default_factory=ApiSchema, alias="schema")
    status: PublishStatus = PublishStatus.DRAFT
    version: int = 1
    description: str | None = None

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, v: str) -> str:
        import re

        if not re.match(SLUG_PATTERN, v):
            raise ValueError(
                "slug must match ^[a-z][a-z0-9_]{1,63}$ (lowercase, digits, underscore)"
            )
        return v


class DynamicApiCreate(ORMModel):
    name: str
    slug: str
    group_id: str | None = None
    module_id: str
    schema_: ApiSchema | None = Field(default=None, alias="schema")
    description: str | None = None

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, v: str) -> str:
        import re

        if not re.match(SLUG_PATTERN, v):
            raise ValueError("slug must match ^[a-z][a-z0-9_]{1,63}$")
        return v


class DynamicApiUpdate(ORMModel):
    name: str | None = None
    slug: str | None = None
    group_id: str | None = None
    module_id: str | None = None
    schema_: ApiSchema | None = Field(default=None, alias="schema")
    status: PublishStatus | None = None
    description: str | None = None


class CodeModule(ORMModel, TimestampMixin):
    """First-class code module — reusable, sandbox-executed."""

    id: str
    name: str
    code: str
    declared_schema: ApiSchema = Field(default_factory=ApiSchema, alias="declaredSchema")
    reuse_count: int = 0
    description: str | None = None


class CodeModuleCreate(ORMModel):
    name: str
    code: str
    declared_schema: ApiSchema | None = Field(default=None, alias="declaredSchema")
    description: str | None = None


class CodeModuleUpdate(ORMModel):
    name: str | None = None
    code: str | None = None
    declared_schema: ApiSchema | None = Field(default=None, alias="declaredSchema")
    description: str | None = None


class ModuleExecuteRequest(ORMModel):
    """Payload for executing a code module in the sandbox."""

    inputs: dict[str, Any] = Field(default_factory=dict)
    timeout: float = Field(default=10.0, ge=0.1, le=30.0)
    memory_mb: int = Field(default=256, ge=0, le=512, alias="memoryMb")


class ModuleExecuteResult(ORMModel):
    """Structured result returned by the sandbox executor."""

    success: bool
    module_id: str | None = None
    result: Any = None
    extras: dict[str, Any] = Field(default_factory=dict)
    logs: str = ""
    error: str | None = None
    duration_ms: int = Field(default=0, alias="durationMs")
    timed_out: bool = Field(default=False, alias="timedOut")
    limits_applied: list[str] = Field(default_factory=list, alias="limitsApplied")


class InvokeRequest(ORMModel):
    """Payload for POST /invoke/{api_id}."""

    inputs: dict[str, Any] = Field(default_factory=dict)
    timeout: float = Field(default=10.0, ge=0.1, le=30.0)
    memory_mb: int = Field(default=256, ge=0, le=512, alias="memoryMb")


class InvokeResult(ORMModel):
    """Unified dynamic-invoke response."""

    api_id: str = Field(alias="apiId")
    slug: str
    version: int
    success: bool
    result: Any = None
    extras: dict[str, Any] = Field(default_factory=dict)
    logs: str = ""
    error: str | None = None
    duration_ms: int = Field(default=0, alias="durationMs")
    timed_out: bool = Field(default=False, alias="timedOut")
    limits_applied: list[str] = Field(default_factory=list, alias="limitsApplied")
    validation: dict[str, Any] = Field(default_factory=dict)


class ApiVersionInfo(ORMModel):
    """A version snapshot available for rollback."""

    api_id: str = Field(alias="apiId")
    version: int
    created_at: str | None = Field(default=None, alias="createdAt")
    schema_: ApiSchema | None = Field(default=None, alias="schema")
