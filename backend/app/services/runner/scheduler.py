"""Minimal timer trigger for workflows (P3).

A schedule is an in-process periodic task that starts a normal run with
``triggeredBy='timer'``. Schedules are intentionally not persisted across
restarts; the workflow definition remains the source of truth.
"""

from __future__ import annotations

import asyncio

from app.core import store
from app.schemas.workflow import ScheduleInfo
from app.services.runner.engine import engine


class ScheduleManager:
    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task] = {}
        self._intervals: dict[str, float] = {}

    def info(self, workflow_id: str) -> ScheduleInfo | None:
        interval = self._intervals.get(workflow_id)
        if interval is None:
            return None
        return ScheduleInfo(
            workflowId=workflow_id,
            intervalSeconds=interval,
            enabled=workflow_id in self._tasks,
        )

    def configure(self, workflow_id: str, interval_seconds: float, enabled: bool = True) -> ScheduleInfo:
        self.stop(workflow_id)
        self._intervals[workflow_id] = interval_seconds
        if enabled:
            self._tasks[workflow_id] = asyncio.create_task(
                self._loop(workflow_id, interval_seconds)
            )
        return self.info(workflow_id)  # type: ignore[return-value]

    def stop(self, workflow_id: str) -> bool:
        task = self._tasks.pop(workflow_id, None)
        self._intervals.pop(workflow_id, None)
        if not task:
            return False
        task.cancel()
        return True

    def stop_all(self) -> None:
        for workflow_id in list(self._tasks):
            self.stop(workflow_id)

    async def _loop(self, workflow_id: str, interval_seconds: float) -> None:
        try:
            while True:
                await asyncio.sleep(interval_seconds)
                workflow = store._workflows.get(workflow_id)
                if workflow and workflow.enabled:
                    engine.start(workflow, {}, triggered_by="timer")
        except asyncio.CancelledError:
            return


scheduler = ScheduleManager()
