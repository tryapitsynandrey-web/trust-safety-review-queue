"""Run the KPI SQL against one simulated week and return typed results."""

from __future__ import annotations

from datetime import datetime
from importlib import resources
from typing import Any

import duckdb
import polars as pl
from pydantic import BaseModel, ConfigDict

from triagedesk.data import IDENTITIES
from triagedesk.model import LABEL_THRESHOLD, signal_column
from triagedesk.policy.schema import Policy

SUBGROUPS = tuple(g for g in IDENTITIES if g != "identity_any")


class _M(BaseModel):
    model_config = ConfigDict(frozen=True)


class QueueSLA(_M):
    queue: str
    target_h: float
    eligible: int
    met: int
    attainment: float | None
    median_h: float | None
    p90_h: float | None
    open_at_week_end: int


class BacklogHour(_M):
    at: datetime
    under_4h: int
    h4_to_24: int
    over_24h: int


class Kappa(_M):
    n: int
    po: float | None
    pe: float | None
    kappa: float | None


class Overturn(_M):
    appeals_decided: int
    overturned: int
    rate: float | None
    lo: float | None
    hi: float | None


class SubgroupFPR(_M):
    subgroup: str
    negatives: int
    false_positives: int
    fpr: float
    lo: float | None
    hi: float | None


class AssistantEval(_M):
    n: int
    agree_with_truth: float | None
    agree_with_reviewer: float | None
    escalation_rate: float | None
    agree_when_confident: float | None
    n_confident: int
    kappa_vs_truth: Kappa


class WeekKPIs(_M):
    sla: list[QueueSLA]
    backlog: list[BacklogHour]
    reviewer_kappa: Kappa
    overturn: Overturn
    assistant: AssistantEval
    throughput_per_reviewer_day: float | None
    decided: int
    unresolved: int


def _sql(name: str) -> str:
    return resources.files("triagedesk.analytics").joinpath(f"sql/{name}.sql").read_text("utf-8")


def _connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute(_sql("_macros"))
    return con


def _rows(con: duckdb.DuckDBPyConnection, name: str, **params: Any) -> list[dict[str, Any]]:
    cur = con.execute(_sql(name), params or None)
    names = [d[0] for d in cur.description or []]
    return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]


def week_kpis(
    items: pl.DataFrame,
    qa: pl.DataFrame,
    policy: Policy,
    week_start: datetime,
    week_end: datetime,
) -> WeekKPIs:
    con = _connect()
    targets = pl.DataFrame(
        {"queue": list(policy.sla_hours), "target_h": [float(v) for v in policy.sla_hours.values()]}
    )
    con.register("items", items)
    con.register("sla_targets", targets)
    sla = [QueueSLA(**r) for r in _rows(con, "sla", week_end=week_end)]
    backlog = [BacklogHour(**r) for r in _rows(con, "backlog", week_start=week_start)]
    con.register("pairs", qa.select("first", "second"))
    reviewer_kappa = Kappa(**_rows(con, "kappa")[0])
    overturn = Overturn(**_rows(con, "overturn")[0])
    decided_human = items.filter((pl.col("queue") != "auto_close") & pl.col("action").is_not_null())
    con.register("pairs", decided_human.select(first="assistant_action", second="truth"))
    assistant = AssistantEval(
        **_rows(con, "assistant")[0], kappa_vs_truth=Kappa(**_rows(con, "kappa")[0])
    )
    tp = _rows(con, "throughput")
    return WeekKPIs(
        sla=sla,
        backlog=backlog,
        reviewer_kappa=reviewer_kappa,
        overturn=overturn,
        assistant=assistant,
        throughput_per_reviewer_day=sum(r["decisions"] for r in tp) / len(tp) if tp else None,
        decided=items.filter(pl.col("action").is_not_null()).height,
        unresolved=items.filter(pl.col("action").is_null()).height,
    )


def subgroup_fpr(scored: pl.DataFrame, policy: Policy) -> list[SubgroupFPR]:
    """False-positive rate of the classifier signals by identity mention (real data)."""
    attrs = [c.attribute for c in policy.clauses]
    flags = scored.select(
        violating=pl.max_horizontal(attrs) >= LABEL_THRESHOLD,
        flagged=pl.max_horizontal([signal_column(a) for a in attrs]) >= policy.signal_threshold,
        identity_any=pl.col("identity_any") >= 0.5,
        **{g: pl.col(g) >= 0.5 for g in SUBGROUPS},
    )
    con = _connect()
    con.register("scored", flags)
    return [SubgroupFPR(**r) for r in _rows(con, "subgroup_fpr")]
