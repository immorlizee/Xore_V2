"""Bidirectional schema validation for dynamic API input/output (P2).

Validates payloads against the API's declared SchemaField list. Type-checking
is deliberately pragmatic: the sandbox returns JSON-compatible values, so we
check Python types after JSON round-trip plus 'url' format (string path/URL).
"""

from __future__ import annotations

from typing import Any

from app.schemas.api_dictionary import ApiSchema, SchemaField

_TYPE_CHECKS = {
    "string": lambda v: isinstance(v, str),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "url": lambda v: isinstance(v, str) and (v.startswith("/") or "://" in v),
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
}


class ValidationError(ValueError):
    pass


def validate_payload(
    payload: dict[str, Any], schema: ApiSchema | None, *, direction: str = "input"
) -> dict[str, Any]:
    """Validate/normalize a payload against schema fields.

    - Required fields must be present.
    - Present fields must match declared type.
    - Unknown fields are passed through (schema is descriptive, not strict).
    - Returns a copy; never mutates input.
    """
    # Be tolerant of raw dicts (e.g. from snapshots) — normalize to ApiSchema.
    if isinstance(schema, dict):
        schema = ApiSchema(**schema)
    if not schema or (not schema.inputs and not schema.outputs):
        return dict(payload)

    fields: list[SchemaField] = schema.inputs if direction == "input" else schema.outputs
    result = dict(payload)
    errors: list[str] = []

    for field in fields:
        if field.name not in result:
            if field.required:
                errors.append(f"missing required {direction} field '{field.name}'")
            elif field.default is not None:
                result[field.name] = field.default
            continue
        value = result[field.name]
        type_name = field.type.value if hasattr(field.type, "value") else str(field.type)
        check = _TYPE_CHECKS.get(type_name)
        if check and not check(value):
            errors.append(
                f"{direction} field '{field.name}' expects {type_name}, got {type(value).__name__}"
            )

    if errors:
        raise ValidationError("; ".join(errors))
    return result
