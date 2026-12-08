"""Render the ops report and the review console. Pages only display numbers from the run."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jinja2 import Environment, PackageLoader, StrictUndefined, select_autoescape

from triagedesk.analytics.kpis import BacklogHour
from triagedesk.pipeline import Summary

# Okabe-Ito, validated with the portfolio palette checker: under 4 h, 4-24 h, over 24 h
AGE_COLOURS = ("#0072B2", "#E69F00", "#D55E00")
AGE_LABELS = ("Under 4 h", "4–24 h", "Over 24 h")


def pct(x: float | None, digits: int = 1) -> str:
    return "n/a" if x is None else f"{x * 100:.{digits}f}%"


def num(x: float | None, digits: int = 2) -> str:
    return "n/a" if x is None else f"{x:.{digits}f}"


def hours(x: float | None) -> str:
    return "n/a" if x is None else (f"{x * 60:.0f} min" if x < 1 else f"{x:.1f} h")


@dataclass(frozen=True)
class Bar:
    x: float
    y: float
    h: float
    fill: str
    tip: str


def backlog_bars(
    backlog: list[BacklogHour], width: float = 840, height: float = 200
) -> tuple[list[Bar], int]:
    """Stacked bars, one per hour; returns the bars and the y-axis maximum."""
    if not backlog:
        return [], 0
    peak = max(b.under_4h + b.h4_to_24 + b.over_24h for b in backlog)
    top = max(10, -(-peak // 50) * 50)  # round up to a multiple of 50
    step = width / len(backlog)
    bars: list[Bar] = []
    for i, b in enumerate(backlog):
        base = height
        tip = (
            f"{b.at:%a %H:%M}: {b.under_4h + b.h4_to_24 + b.over_24h} open "
            f"({b.under_4h} under 4 h, {b.h4_to_24} 4–24 h, {b.over_24h} over 24 h)"
        )
        for value, fill in zip((b.under_4h, b.h4_to_24, b.over_24h), AGE_COLOURS, strict=True):
            if value:
                h = value / top * height
                base -= h
                bars.append(Bar(round(i * step, 2), round(base, 2), round(h, 2), fill, tip))
    return bars, top


def headline(summary: Summary) -> dict[str, Any]:
    human = [q for q in summary.week.sla if q.queue != "auto_close"]
    eligible = sum(q.eligible for q in human)
    met = sum(q.met for q in human)
    peak = max(
        summary.week.backlog, key=lambda b: b.under_4h + b.h4_to_24 + b.over_24h, default=None
    )
    cf = {o.order: o for o in summary.counterfactual}
    fpr = {f.subgroup: f for f in summary.subgroup_fpr}
    return {
        "sla_overall": met / eligible if eligible else None,
        "sla_met": met,
        "sla_eligible": eligible,
        "peak": peak,
        "peak_total": (peak.under_4h + peak.h4_to_24 + peak.over_24h) if peak else 0,
        "priority": cf.get("priority"),
        "fifo": cf.get("fifo"),
        "fpr_all": fpr.get("all comments"),
        "fpr_none": fpr.get("no identity"),
        "fpr_top": summary.subgroup_fpr[0] if summary.subgroup_fpr else None,
    }


def _env() -> Environment:
    env = Environment(
        loader=PackageLoader("triagedesk.report", "templates"),
        autoescape=select_autoescape(["html", "j2"]),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters.update(pct=pct, num=num, hours=hours)
    return env


def render_report(summary: Summary) -> str:
    bars, top = backlog_bars(summary.week.backlog)
    return (
        _env()
        .get_template("report.html.j2")
        .render(
            s=summary,
            h=headline(summary),
            bars=bars,
            y_top=top,
            age=list(zip(AGE_LABELS, AGE_COLOURS, strict=True)),
            fpr_max=_axis_max([f.hi or f.fpr for f in summary.subgroup_fpr]),
        )
    )


def _axis_max(values: list[float]) -> float:
    """Round the largest value up to the next tenth, so the dot plot has tidy ticks."""
    top = max(values, default=0.1)
    return max(0.1, -(-round(top * 100) // 10) / 10)


def render_console(payload: dict[str, Any]) -> str:
    return _env().get_template("console.html.j2").render(payload=payload)


def build_site(summary: Summary, payload: dict[str, Any], out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    pages = {
        out / "index.html": render_report(summary),
        out / "console.html": render_console(payload),
    }
    for path, html in pages.items():
        path.write_text(html, encoding="utf-8")
    return list(pages)
