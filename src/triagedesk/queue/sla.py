"""SLA intervals: from a report (or a re-open) to the decision that closes it."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

type Kind = Literal["reported", "reopened", "decided"]


@dataclass(frozen=True)
class Interval:
    start: datetime
    end: datetime | None

    def hours(self, now: datetime) -> float:
        return ((self.end or now) - self.start).total_seconds() / 3600.0


class SLAError(ValueError):
    """Events for one item are out of order."""


def intervals(events: list[tuple[datetime, Kind]]) -> list[Interval]:
    """Split one item's events into SLA intervals.

    A report opens an interval and a decision closes it. A re-open after a decision starts a
    new interval. Further reports while an interval is open do not restart the clock.
    """
    out: list[Interval] = []
    start: datetime | None = None
    for when, kind in sorted(events, key=lambda e: e[0]):
        if kind in ("reported", "reopened"):
            if kind == "reopened" and not out:
                raise SLAError("an item cannot be re-opened before its first decision")
            if start is None:
                start = when
        else:
            if start is None:
                raise SLAError(f"decision at {when.isoformat()} has no open report")
            out.append(Interval(start, when))
            start = None
    if start is not None:
        out.append(Interval(start, None))
    return out


def met(interval: Interval, target_hours: float, now: datetime) -> bool | None:
    """True or False once the outcome is known; None while still open and inside target."""
    elapsed = interval.hours(now)
    if interval.end is None:
        return False if elapsed > target_hours else None
    return elapsed <= target_hours
