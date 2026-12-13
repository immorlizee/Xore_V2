"""Common shared types for all data contracts."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ORMModel(BaseModel):
    """Base model that tolerates ORM/attribute-style objects."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class ApiResponse(BaseModel, Generic[T]):
    """Standard envelope for API responses."""

    code: int = 0
    message: str = "ok"
    data: T | None = None


class PageParams(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=200)


class PublishStatus(str, Enum):
    """API/node publish state — drives the gray-out rule in node dictionary."""

    DRAFT = "draft"
    PUBLISHED = "published"
    DISABLED = "disabled"


class RunState(str, Enum):
    """Workflow run lifecycle states."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    CANCELLED = "cancelled"


class WidgetType(str, Enum):
    """Workbench canvas component types (v10)."""

    LABEL = "label"
    INPUT = "input"
    TEXT_DISPLAY = "text_display"
    IMAGE_DISPLAY = "image_display"
    LIST = "list"
    WORKFLOW_BUTTON = "workflow_button"


class FieldType(str, Enum):
    """Schema field types used for connection type-checking."""

    STRING = "string"
    NUMBER = "number"
    BOOLEAN = "boolean"
    URL = "url"
    OBJECT = "object"
    ARRAY = "array"


class TimestampMixin(BaseModel):
    created_at: datetime | None = None
    updated_at: datetime | None = None


def utcnow() -> datetime:
    from datetime import UTC

    return datetime.now(UTC)
