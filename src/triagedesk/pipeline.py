"""Everything `triagedesk run` does, as functions that tests can call on small frames."""

from __future__ import annotations

import hashlib
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
from pydantic import BaseModel, ConfigDict

from triagedesk import __version__
from triagedesk.analytics.kpis import SubgroupFPR, WeekKPIs, subgroup_fpr, week_kpis
from triagedesk.audit import AuditLog
from triagedesk.data import CIVIL_COMMENTS, load_comments, require
from triagedesk.model import train_and_score
from triagedesk.policy.schema import Policy
from triagedesk.simulate import WEEK_MINUTES, WEEK_START, Config, Order, sample_week, simulate

WEEK_END = WEEK_START + timedelta(minutes=WEEK_MINUTES)


class _M(BaseModel):
    model_config = ConfigDict(frozen=True)


class OrderOutcome(_M):
    order: str
    severe_n: int
    severe_median_h: float | None
    severe_p90_h: float | None
    urgent_sla: float | None
    specialist_sla: float | None
    standard_median_h: float | None
    standard_p90_h: float | None
    unresolved: int


class Manifest(_M):
    triagedesk_version: str
    created_utc: str
    git_commit: str | None
    seed: int
    n_items: int
    policy_version: str
    dataset_repo: str
    dataset_revision: str
    dataset_sha256: str
    n_train_sample: int
    n_scored: int


class Summary(_M):
    manifest: Manifest
    week: WeekKPIs
    counterfactual: list[OrderOutcome]
    subgroup_fpr: list[SubgroupFPR]


def _git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def scored_test_split(cache_dir: Path, policy: Policy, seed: int, n_train: int) -> pl.DataFrame:
    """Test-split comments with classifier signals; cached per seed and training size."""
    attributes = [c.attribute for c in policy.clauses]
    key = hashlib.sha256(",".join(attributes).encode()).hexdigest()[:8]
    path = (
        cache_dir
        / "civilcomments"
        / f"scored-{CIVIL_COMMENTS.sha256[:12]}-{key}-s{seed}-n{n_train}.parquet"
    )
    require(cache_dir)
    # shortcut: derived Parquet caches are trusted once written; delete data/cache to rebuild
    if path.is_file():
        return pl.read_parquet(path)
    comments = load_comments(cache_dir)
    scored = train_and_score(
        comments.filter(pl.col("split") == "train"),
        comments.filter(pl.col("split") == "test"),
        attributes,
        n_train=n_train,
        seed=seed,
    )
    scored.write_parquet(path)
    return scored


def outcome(items: pl.DataFrame, kpis: WeekKPIs, order: Order) -> OrderOutcome:
    waits = items.with_columns(
        wait_h=(pl.col("decided_at") - pl.col("arrival")).dt.total_seconds() / 3600.0
    )
    severe = waits.filter(pl.col("severity") >= 3)
    standard = waits.filter(pl.col("queue") == "standard")
    sla = {q.queue: q.attainment for q in kpis.sla}

    def q(df: pl.DataFrame, p: float) -> float | None:
        s = df["wait_h"].drop_nulls()
        return float(s.quantile(p) or 0.0) if s.len() else None

    return OrderOutcome(
        order=order,
        severe_n=severe.height,
        severe_median_h=q(severe, 0.5),
        severe_p90_h=q(severe, 0.9),
        urgent_sla=sla.get("urgent"),
        specialist_sla=sla.get("specialist"),
        standard_median_h=q(standard, 0.5),
        standard_p90_h=q(standard, 0.9),
        unresolved=kpis.unresolved,
    )


def run(
    scored: pl.DataFrame, policy: Policy, config: Config, out_dir: Path, *, n_train: int
) -> Summary:
    week = sample_week(scored, policy, config)
    results: dict[str, Any] = {}
    outcomes: list[OrderOutcome] = []
    for order in ("priority", "fifo"):
        r = simulate(week, policy, config, order)
        k = week_kpis(r.items, r.qa, policy, WEEK_START, WEEK_END)
        results[order] = (r, k)
        outcomes.append(outcome(r.items, k, order))
    primary, kpis = results["priority"]
    out_dir.mkdir(parents=True, exist_ok=True)
    primary.items.write_parquet(out_dir / "items.parquet")
    primary.qa.write_parquet(out_dir / "qa.parquet")
    log = AuditLog(out_dir / "audit.jsonl")
    log.path.unlink(missing_ok=True)  # a new run is a new log; the old one is not edited
    log.append(primary.events)
    return Summary(
        manifest=Manifest(
            triagedesk_version=__version__,
            created_utc=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            git_commit=_git_commit(),
            seed=config.seed,
            n_items=config.n_items,
            policy_version=policy.version,
            dataset_repo=CIVIL_COMMENTS.repo,
            dataset_revision=CIVIL_COMMENTS.revision,
            dataset_sha256=CIVIL_COMMENTS.sha256,
            n_train_sample=n_train,
            n_scored=scored.height,
        ),
        week=kpis,
        counterfactual=outcomes,
        subgroup_fpr=subgroup_fpr(scored, policy),
    )


def write_summary(summary: Summary, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(summary.model_dump_json(indent=2) + "\n", encoding="utf-8")


def read_summary(path: Path) -> Summary:
    return Summary.model_validate_json(path.read_text(encoding="utf-8"))
