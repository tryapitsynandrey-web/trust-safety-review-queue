from datetime import datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from triagedesk.audit import AuditLog, Event, current_state

T0 = datetime(2026, 12, 1, 9)


def ev(minutes: int, kind: str, action: str | None = None, item: int = 1) -> Event:
    return Event.model_validate(
        {
            "ts": T0 + timedelta(minutes=minutes),
            "item_id": item,
            "kind": kind,
            "actor": "t",
            "policy_version": "v1",
            "action": action,
        }
    )


def test_log_only_appends(tmp_path: Path) -> None:
    log = AuditLog(tmp_path / "audit.jsonl")
    assert log.read() == []
    log.append([ev(0, "reported")])
    first = (tmp_path / "audit.jsonl").read_text()
    log.append([ev(5, "decided", "remove")])
    assert (tmp_path / "audit.jsonl").read_text().startswith(first)
    assert [e.kind for e in log.read()] == ["reported", "decided"]


def test_log_exposes_no_update_or_delete_path() -> None:
    public = {name for name in dir(AuditLog) if not name.startswith("_")}
    assert public == {"append", "read", "path"}


def test_events_are_immutable() -> None:
    e = ev(0, "reported")
    with pytest.raises(ValidationError):
        e.action = "remove"  # type: ignore[misc]


def test_unknown_event_kind_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ev(0, "edited")


def test_state_is_rebuilt_from_the_log_alone() -> None:
    events = [
        ev(0, "reported"),
        ev(10, "decided", "remove"),
        ev(60, "reopened"),
        ev(400, "appeal_decided", "no_action"),
        ev(1, "reported", item=2),
    ]
    state = current_state(reversed(events))  # order on disk must not matter
    assert state[1] == ("closed", "no_action")
    assert state[2] == ("open", None)
    assert current_state(events[:3])[1] == ("open", "remove")
