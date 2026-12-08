"""One seeded week of queue traffic over real Civil Comments items.

Real: comment text, crowd labels, identity mentions, classifier signals.
Synthetic (seeded): which items get reported and when, report counts, reach,
reviewer rota and speed, reviewer mistakes, QA double reviews and appeals.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

import numpy as np
import polars as pl
from numpy.typing import NDArray

from triagedesk.assistant import Suggestion, suggest
from triagedesk.audit import Action, Event
from triagedesk.model import LABEL_THRESHOLD, signal_column
from triagedesk.policy.schema import Policy
from triagedesk.queue.triage import AGE_CAP_HOURS, Triage, triage

type Order = Literal["priority", "fifo"]

WEEK_START = datetime(2026, 11, 30)  # a Monday
WEEK_MINUTES = 7 * 24 * 60
APPEAL_TARGET_MIN = 6 * 60
ACTIONS: tuple[Action, ...] = ("remove", "label", "no_action")


@dataclass(frozen=True)
class Reviewer:
    id: str
    specialist: bool
    error_rate: float
    shift: tuple[int, int]  # start and end hour of day, end exclusive

    def on_shift(self, minute: int) -> bool:
        hour = (minute // 60) % 24
        start, end = self.shift
        return start <= hour < end


DEFAULT_ROTA: tuple[Reviewer, ...] = (
    Reviewer("rev-01", False, 0.04, (8, 16)),
    Reviewer("rev-02", False, 0.06, (8, 16)),
    Reviewer("rev-03", False, 0.08, (8, 16)),
    Reviewer("rev-04", False, 0.05, (16, 24)),
    Reviewer("rev-05", False, 0.10, (16, 24)),
    Reviewer("rev-06", False, 0.07, (0, 8)),
    Reviewer("spc-01", True, 0.03, (8, 16)),
    Reviewer("spc-02", True, 0.04, (16, 24)),
)


@dataclass(frozen=True)
class Config:
    n_items: int = 4_000
    seed: int = 0
    qa_share: float = 0.10
    appeal_share: float = 0.20
    rota: tuple[Reviewer, ...] = DEFAULT_ROTA


@dataclass
class _Item:
    idx: int
    item_id: int
    arrival: int  # minutes since WEEK_START
    handling: int  # minutes of reviewer time
    triage: Triage
    suggestion: Suggestion
    picked_at: int | None = None
    reviewer: str | None = None

    @property
    def queue(self) -> str:
        return self.triage.route

    @property
    def decided_at(self) -> int | None:
        return None if self.picked_at is None else self.picked_at + self.handling


def true_action(policy: Policy, labels: Mapping[str, float]) -> tuple[Action, str | None]:
    """What the policy says when applied to the crowd labels instead of the signals."""
    hits = [c for c in policy.clauses if labels.get(c.attribute, 0.0) >= LABEL_THRESHOLD]
    if not hits:
        return "no_action", None
    lead = max(hits, key=lambda c: (c.severity, labels[c.attribute]))
    return lead.action, lead.id


def _ts(minute: float) -> datetime:
    return WEEK_START + timedelta(minutes=float(minute))


def _arrival_minutes(rng: np.random.Generator, n: int) -> NDArray[np.int64]:
    hours = np.arange(7 * 24)
    # evening peak around 20:00, quiet before dawn; weekends 20% busier
    rate = 1.0 + 0.7 * np.sin(2 * np.pi * ((hours % 24) - 14) / 24)
    rate = rate * np.where(hours // 24 >= 5, 1.2, 1.0)
    chosen = rng.choice(hours, size=n, p=rate / rate.sum())
    return np.sort(chosen * 60 + rng.integers(0, 60, size=n))


def _worst(df: pl.DataFrame, attrs: list[str]) -> NDArray[np.float64]:
    return np.asarray(df.select(pl.max_horizontal(attrs)).to_series().to_numpy(), dtype=np.float64)


def sample_week(scored: pl.DataFrame, policy: Policy, config: Config) -> pl.DataFrame:
    """Pick reported items and draw everything that must be equal across queue orders."""
    if config.n_items > scored.height:
        raise ValueError(f"asked for {config.n_items} items, only {scored.height} available")
    rng = np.random.default_rng(config.seed)
    attrs = [c.attribute for c in policy.clauses]
    worst = _worst(scored, attrs)
    weights = 0.02 + worst  # worse content is reported more often
    take = rng.choice(scored.height, size=config.n_items, replace=False, p=weights / weights.sum())
    week: pl.DataFrame = scored[np.sort(take).tolist()]
    worst = _worst(week, attrs)
    n = week.height
    return week.with_columns(
        pl.Series("arrival_min", _arrival_minutes(rng, n)),
        pl.Series("reports", 1 + rng.poisson(0.3 + 4.0 * worst)),
        pl.Series("reach", np.round(rng.lognormal(6.0, 1.5, n)).astype(np.int64)),
        pl.Series("handling_min", np.maximum(1, np.round(rng.lognormal(math.log(5.5), 0.5, n)))),
        pl.Series("u_error", rng.random(n)),
        pl.Series("u_choice", rng.random(n)),
        pl.Series("u_qa", rng.random(n)),
        pl.Series("u_qa_error", rng.random(n)),
        pl.Series("u_appeal", rng.random(n)),
        pl.Series("appeal_delay_min", rng.exponential(12 * 60, n)),
    )


def review(
    truth: Action, borderline: float, error_rate: float, u_error: float, u_choice: float
) -> Action:
    """A reviewer's call: right unless the error draw hits; harder on items the crowd split on."""
    if u_error >= error_rate + 0.25 * borderline:
        return truth
    others: list[Action] = [a for a in ACTIONS if a != truth]
    return others[min(int(u_choice * len(others)), len(others) - 1)]


def _pick(pool: list[_Item], minute: int, order: Order) -> _Item:
    if order == "fifo":
        return min(pool, key=lambda i: (i.arrival, i.idx))

    def score(i: _Item) -> tuple[float, int, int]:
        waited = min((minute - i.arrival) / 60.0, AGE_CAP_HOURS)
        return (i.triage.base_priority + 2.0 * waited, -i.arrival, -i.idx)

    return max(pool, key=score)


def _run_queue(items: list[_Item], rota: tuple[Reviewer, ...], order: Order) -> None:
    """Minute by minute: each free reviewer on shift takes the next eligible item."""
    arrivals = sorted((i for i in items if i.queue != "auto_close"), key=lambda i: i.arrival)
    pending: list[_Item] = []
    free_at = {r.id: 0 for r in rota}
    nxt = 0
    for minute in range(WEEK_MINUTES):
        while nxt < len(arrivals) and arrivals[nxt].arrival <= minute:
            pending.append(arrivals[nxt])
            nxt += 1
        for r in rota:
            if not pending:
                break
            if free_at[r.id] > minute or not r.on_shift(minute):
                continue
            # skill-based routing: specialists clear their own queue first, then help
            # elsewhere; generalists never take specialist items
            own = [i for i in pending if i.queue == "specialist"] if r.specialist else []
            pool = own or [i for i in pending if r.specialist or i.queue != "specialist"]
            if not pool:
                continue
            item = _pick(pool, minute, order)
            pending.remove(item)
            item.picked_at, item.reviewer = minute, r.id
            free_at[r.id] = minute + item.handling


@dataclass(frozen=True)
class WeekResult:
    items: pl.DataFrame
    events: list[Event]
    qa: pl.DataFrame


def _build_items(week: pl.DataFrame, policy: Policy) -> list[_Item]:
    attrs = [c.attribute for c in policy.clauses]
    items: list[_Item] = []
    for idx, row in enumerate(week.iter_rows(named=True)):
        signals = {a: float(row[signal_column(a)]) for a in attrs}
        t = triage(policy, signals, int(row["reports"]), int(row["reach"]))
        handling = int(row["handling_min"]) * (2 if t.route == "specialist" else 1)
        items.append(
            _Item(
                idx, int(row["id"]), int(row["arrival_min"]), handling, t, suggest(policy, signals)
            )
        )
    return items


def simulate(week: pl.DataFrame, policy: Policy, config: Config, order: Order) -> WeekResult:
    items = _build_items(week, policy)
    _run_queue(items, config.rota, order)
    by_id = {r.id: r for r in config.rota}
    attrs = [c.attribute for c in policy.clauses]
    v = policy.version
    events: list[Event] = []
    qa_rows: list[dict[str, Any]] = []
    out: list[dict[str, Any]] = []

    def log(minute: float, item: _Item, kind: Any, actor: str, **kw: Any) -> None:
        events.append(
            Event(
                ts=_ts(minute), item_id=item.item_id, kind=kind, actor=actor, policy_version=v, **kw
            )
        )

    for item, row in zip(items, week.iter_rows(named=True), strict=True):
        labels = {a: float(row[a]) for a in attrs}
        truth, truth_clause = true_action(policy, labels)
        borderline = 1.0 - abs(2.0 * max(labels.values()) - 1.0)
        t, s = item.triage, item.suggestion
        log(item.arrival, item, "reported", "reporter", rationale=f"{row['reports']} reports")
        log(
            item.arrival,
            item,
            "routed",
            "triage",
            queue=item.queue,
            clause_ids=t.clause_ids,
            rationale=f"severity {t.severity}, signal {t.max_signal:.2f}",
        )
        action: Action | None = None
        decided_at: int | None = None
        appealed_at: float | None = None
        overturned: bool | None = None
        reviewer_id: str | None = None
        if item.queue == "auto_close":
            action, decided_at, reviewer_id = "no_action", item.arrival, "system"
            log(
                item.arrival,
                item,
                "auto_closed",
                "system",
                action="no_action",
                rationale="matched the auto-close rule",
            )
        else:
            log(
                item.arrival,
                item,
                "assistant_suggested",
                "assistant-mock",
                action=s.action,
                clause_ids=s.clause_ids,
                rationale=s.reason,
            )
            if item.decided_at is not None and item.decided_at <= WEEK_MINUTES and item.reviewer:
                reviewer = by_id[item.reviewer]
                decided_at, reviewer_id = item.decided_at, reviewer.id
                action = review(
                    truth,
                    borderline,
                    reviewer.error_rate,
                    float(row["u_error"]),
                    float(row["u_choice"]),
                )
                log(
                    decided_at,
                    item,
                    "decided",
                    reviewer.id,
                    action=action,
                    queue=item.queue,
                    rationale="reviewer decision",
                )
                # QA double reviews happen off-queue and use no rota capacity
                peers = [
                    r
                    for r in config.rota
                    if r.id != reviewer.id and (r.specialist or item.queue != "specialist")
                ]
                if peers and float(row["u_qa"]) < config.qa_share:
                    peer = peers[item.idx % len(peers)]
                    second = review(
                        truth,
                        borderline,
                        peer.error_rate,
                        float(row["u_qa_error"]),
                        float(row["u_choice"]),
                    )
                    qa_rows.append(
                        {
                            "item_id": item.item_id,
                            "first": action,
                            "second": second,
                            "queue": item.queue,
                        }
                    )
                    log(decided_at, item, "qa_reviewed", peer.id, action=second)
                if action == "remove" and float(row["u_appeal"]) < config.appeal_share:
                    at = decided_at + float(row["appeal_delay_min"])
                    if at < WEEK_MINUTES:
                        appealed_at = at
                        log(at, item, "reopened", "author", rationale="appeal")
                        if at + APPEAL_TARGET_MIN <= WEEK_MINUTES:
                            # appeals go to a senior team; modelled as applying the policy exactly
                            overturned = truth != action
                            log(
                                at + APPEAL_TARGET_MIN,
                                item,
                                "appeal_decided",
                                "appeals",
                                action=truth,
                                clause_ids=(truth_clause,) if truth_clause else (),
                                rationale="overturned" if overturned else "upheld",
                            )
        out.append(
            {
                "item_id": item.item_id,
                "comment_text": row["comment_text"],
                "arrival": _ts(item.arrival),
                "queue": item.queue,
                "severity": t.severity,
                "max_signal": t.max_signal,
                "clause_ids": ",".join(t.clause_ids),
                "reports": int(row["reports"]),
                "reach": int(row["reach"]),
                "priority": t.base_priority,
                "picked_at": _ts(item.picked_at)
                if decided_at is not None and item.picked_at is not None
                else None,
                "decided_at": _ts(decided_at) if decided_at is not None else None,
                "reviewer": reviewer_id,
                "action": action,
                "truth": truth,
                "truth_clause": truth_clause,
                "assistant_action": s.action,
                "assistant_confidence": s.confidence,
                "assistant_escalate": s.escalate,
                "assistant_clauses": ",".join(s.clause_ids),
                "appealed_at": _ts(appealed_at) if appealed_at is not None else None,
                "overturned": overturned,
                **{signal_column(a): float(row[signal_column(a)]) for a in attrs},
            }
        )
    events.sort(key=lambda e: (e.ts, e.item_id))
    qa = pl.DataFrame(
        qa_rows,
        schema={"item_id": pl.Int64, "first": pl.String, "second": pl.String, "queue": pl.String},
    )
    return WeekResult(pl.DataFrame(out, infer_schema_length=None), events, qa)
