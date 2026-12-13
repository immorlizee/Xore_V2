"""Deck state bus (optimistic-lock revision) — shared front/middle state."""

from __future__ import annotations

from threading import Lock

from fastapi import APIRouter
from pydantic import BaseModel, Field

router = APIRouter(prefix="/deck", tags=["deck-state"])

_lock = Lock()
_state: dict = {"revision": 0, "data": {}}


class DeckState(BaseModel):
    revision: int
    data: dict = Field(default_factory=dict)


class DeckStateUpdate(BaseModel):
    base_revision: int = Field(alias="baseRevision")
    data: dict


@router.get("/state", response_model=DeckState, summary="Get deck state")
def get_state() -> DeckState:
    with _lock:
        return DeckState(revision=_state["revision"], data=dict(_state["data"]))


@router.post("/state", response_model=DeckState, summary="Update deck state (optimistic lock)")
def set_state(payload: DeckStateUpdate) -> DeckState:
    with _lock:
        if payload.base_revision != _state["revision"]:
            from fastapi import HTTPException

            raise HTTPException(409, f"revision conflict: current={_state['revision']}")
        _state["revision"] += 1
        _state["data"] = dict(payload.data)
        return DeckState(revision=_state["revision"], data=dict(_state["data"]))
