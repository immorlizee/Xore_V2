"""Seed data for P2 — creates the screen-mirror dynamic API via the standard flow.

Deliberately uses the same module -> API -> dictionary path as any user-created
API: there is NO 'built-in API' special case (v10 design). It exists as an early
integration-test capability before release.
"""

from __future__ import annotations

from app.core import store
from app.schemas.api_dictionary import ApiGroup, ApiSchema, CodeModule, DynamicApi
from app.schemas.common import PublishStatus

MIRROR_SLUG = "screen_mirror_status"
MIRROR_MODULE_NAME = "ScreenMirrorStatus"
MIRROR_CODE = '''# @schema: {"inputs":[{"name":"serial","type":"string","required":false,"default":""}],"outputs":[{"name":"result","type":"object"}]}
import json
serial = inputs.get("serial", "")
result = {"service": "mirror", "serial": serial, "hint": "use /ws/screen/{serial} for frames"}
'''


def seed_mirror_api() -> None:
    """Idempotent seeding: only create when the slug is absent."""
    if MIRROR_SLUG in store._api_slugs:
        return

    module = CodeModule(
        id=f"mod_{MIRROR_SLUG}",
        name=MIRROR_MODULE_NAME,
        code=MIRROR_CODE,
        declared_schema=ApiSchema(
            inputs=[{"name": "serial", "type": "string", "required": False, "default": ""}],
            outputs=[{"name": "result", "type": "object"}],
        ),
        description="System module for screen mirror status (seeded)",
    )
    store.save_module(module)

    api = DynamicApi(
        id=f"api_{MIRROR_SLUG}",
        name="投屏状态（联调测试）",
        slug=MIRROR_SLUG,
        module_id=module.id,
        schema_=ApiSchema(
            inputs=[{"name": "serial", "type": "string", "required": False, "default": ""}],
            outputs=[{"name": "result", "type": "object"}],
        ),
        status=PublishStatus.PUBLISHED,
        description="Seeded mirror status API for early integration testing",
    )
    store.save_api(api)
    store.snapshot_api(api)
