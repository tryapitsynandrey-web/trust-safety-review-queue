"""Append-only decision log.

The application can only append events and read them back. There is no update or
delete path. This is not tamper-proof storage: anyone with file access can still
edit the JSONL file.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

type EventKind = Literal[
    "reported",
    "routed",
    "assistant_suggested",
    "auto_closed",
    "decided",
    "qa_reviewed",
    "reopened",
    "appeal_decided",
]
type Action = Literal["remove", "label", "no_action"]


class Event(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ts: datetime
    item_id: int
    kind: EventKind
    actor: str
    policy_version: str
    action: Action | None = None
    clause_ids: tuple[str, ...] = ()
    queue: str | None = None
    rationale: str = ""


class AuditLog:
    """A JSONL file opened only for appending."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        return self._path

    def append(self, events: Iterable[Event]) -> int:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        n = 0
        with self._path.open("a", encoding="utf-8") as out:
            for event in events:
                out.write(event.model_dump_json() + "\n")
                n += 1
        return n

    def read(self) -> list[Event]:
        if not self._path.is_file():
            return []
        with self._path.open(encoding="utf-8") as src:
            return [Event.model_validate_json(line) for line in src if line.strip()]


_CLOSING = frozenset({"auto_closed", "decided", "appeal_decided"})


def current_state(events: Iterable[Event]) -> dict[int, tuple[str, Action | None]]:
    """Rebuild each item's status and current action from the log alone."""
    state: dict[int, tuple[str, Action | None]] = {}
    for e in sorted(events, key=lambda e: e.ts):
        status, action = state.get(e.item_id, ("open", None))
        if e.kind in _CLOSING:
            state[e.item_id] = ("closed", e.action)
        elif e.kind == "reopened":
            state[e.item_id] = ("open", action)
        elif e.kind == "reported" and e.item_id not in state:
            state[e.item_id] = ("open", None)
        else:
            state[e.item_id] = (status, action)
    return state
