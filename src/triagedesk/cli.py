"""Command line: fetch, run, report, readme, demo."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import polars as pl
import typer

from triagedesk.data import DataIntegrityError, MissingDataError, fetch
from triagedesk.pipeline import read_summary, run, scored_test_split, write_summary
from triagedesk.policy import PolicyError, load_policy
from triagedesk.report.build import build_site
from triagedesk.report.console_data import console_payload
from triagedesk.report.readme import update_readme
from triagedesk.simulate import Config

app = typer.Typer(add_completion=False, no_args_is_help=True)

CacheDir = Annotated[Path, typer.Option(help="Where the dataset archive is cached.")]
OutDir = Annotated[Path, typer.Option(help="Run outputs: items, QA pairs, audit log.")]
SummaryPath = Annotated[Path, typer.Option(help="The summary artefact.")]
PolicyPath = Annotated[Path | None, typer.Option(help="Policy YAML; default is the bundled v1.")]

DEFAULT_CACHE = Path("data/cache")
DEFAULT_OUT = Path("data/run")
DEFAULT_SUMMARY = Path("artefacts/summary.json")
DEFAULT_SITE = Path("site")
RUN_POLICY = "policy.json"


def _fail(message: str) -> typer.Exit:
    typer.echo(f"error: {message}", err=True)
    return typer.Exit(2)


@app.command("fetch")
def fetch_cmd(cache_dir: CacheDir = DEFAULT_CACHE) -> None:
    """Download the pinned CivilComments-WILDS archive and check its sha256."""
    try:
        typer.echo(f"ok  {fetch(cache_dir)}")
    except DataIntegrityError as exc:
        raise _fail(str(exc)) from None


@app.command("run")
def run_cmd(
    cache_dir: CacheDir = DEFAULT_CACHE,
    out_dir: OutDir = DEFAULT_OUT,
    summary: SummaryPath = DEFAULT_SUMMARY,
    policy_path: PolicyPath = None,
    seed: int = 0,
    n_items: Annotated[int, typer.Option(min=100, max=20_000)] = 4_000,
    n_train: Annotated[int, typer.Option(min=1_000)] = 80_000,
) -> None:
    """Train the classifier, simulate one week in both queue orders, compute KPIs."""
    try:
        policy = load_policy(policy_path)
        scored = scored_test_split(cache_dir, policy, seed, n_train)
    except (MissingDataError, DataIntegrityError, PolicyError) as exc:
        raise _fail(str(exc)) from None
    result = run(scored, policy, Config(n_items=n_items, seed=seed), out_dir, n_train=n_train)
    # the report renders clauses from the policy this run used, not the bundled default
    (out_dir / RUN_POLICY).write_text(policy.model_dump_json(indent=2), encoding="utf-8")
    write_summary(result, summary)
    typer.echo(f"wrote {summary} and {out_dir}/")


@app.command("report")
def report_cmd(
    summary: SummaryPath = DEFAULT_SUMMARY,
    out_dir: OutDir = DEFAULT_OUT,
    site: Annotated[Path, typer.Option(help="Output folder for the static pages.")] = DEFAULT_SITE,
) -> None:
    """Render the ops report and the review console."""
    items_path = out_dir / "items.parquet"
    if not summary.is_file() or not items_path.is_file():
        raise _fail("no run outputs found; run `triagedesk run` first")
    s = read_summary(summary)
    run_policy = out_dir / RUN_POLICY
    if not run_policy.is_file():
        raise _fail(f"{run_policy} not found; rerun `triagedesk run` so the report uses its policy")
    try:
        policy = load_policy(run_policy)
    except PolicyError as exc:
        raise _fail(str(exc)) from None
    payload = console_payload(pl.read_parquet(items_path), policy, seed=s.manifest.seed)
    for page in build_site(s, payload, site):
        typer.echo(f"wrote {page}")


@app.command("readme")
def readme_cmd(summary: SummaryPath = DEFAULT_SUMMARY, readme: Path = Path("README.md")) -> None:
    """Rewrite the README results block from the summary."""
    if not summary.is_file():
        raise _fail(f"{summary} not found; run `triagedesk run` first")
    update_readme(readme, read_summary(summary))
    typer.echo(f"updated {readme}")


@app.command("demo")
def demo_cmd(cache_dir: CacheDir = DEFAULT_CACHE) -> None:
    """fetch + run + report with defaults."""
    fetch_cmd(cache_dir)
    run_cmd(cache_dir)
    report_cmd()


@app.command("audit")
def audit_cmd(item_id: int, out_dir: OutDir = DEFAULT_OUT) -> None:
    """Print the audit trail of one item from the run's append-only log."""
    from triagedesk.audit import AuditLog

    events = [e for e in AuditLog(out_dir / "audit.jsonl").read() if e.item_id == item_id]
    if not events:
        raise _fail(f"no events for item {item_id}")
    for e in events:
        typer.echo(json.dumps(e.model_dump(mode="json"), ensure_ascii=False))
