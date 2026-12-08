"""Rewrite the README results block from the summary artefact."""

from __future__ import annotations

from pathlib import Path

from triagedesk.pipeline import Summary
from triagedesk.report.build import headline, hours, num, pct

START, END = "<!-- results:start -->", "<!-- results:end -->"


def results_markdown(s: Summary) -> str:
    h = headline(s)
    pr, ff, ov = h["priority"], h["fifo"], s.week.overturn
    rows: list[tuple[str, str, str]] = [
        ("Severity 3–4 items, median wait", hours(pr.severe_median_h), hours(ff.severe_median_h)),
        (
            "Severity 3–4 items, 90th percentile wait (decided items)",
            hours(pr.severe_p90_h),
            hours(ff.severe_p90_h),
        ),
        ("Urgent queue SLA met (4 h, eligible items)", pct(pr.urgent_sla), pct(ff.urgent_sla)),
        (
            "Specialist queue SLA met (12 h, eligible items)",
            pct(pr.specialist_sla),
            pct(ff.specialist_sla),
        ),
        (
            "Standard queue, 90th percentile wait (decided items)",
            hours(pr.standard_p90_h),
            hours(ff.standard_p90_h),
        ),
        ("Unresolved at week end", str(pr.unresolved), str(ff.unresolved)),
    ]
    lines = [
        "**Simulated week** (synthetic traffic over real comments): "
        "priority order vs first in, first out. Waits run from report to decision and "
        "cover decided items; SLA rates use the eligibility rule in docs/kpi-definitions.md.",
        "",
        "| Measure | Priority | FIFO |",
        "|---|---|---|",
        *(f"| {m} | {a} | {b} |" for m, a, b in rows),
        "",
        f"Reviewer agreement on QA double reviews: κ {num(s.week.reviewer_kappa.kappa)} "
        f"(n = {s.week.reviewer_kappa.n}). Removals overturned on appeal: "
        f"{pct(ov.rate)} ({ov.overturned} of {ov.appeals_decided} appealed removals decided "
        "within the week).",
        "",
        "**Real data**: classifier false-positive rate on comments "
        "the crowd did not rate as violating.",
        "",
        "| Comments that mention | Non-violating comments | Flagged | FPR (95% CI) |",
        "|---|---|---|---|",
        *(
            f"| {f.subgroup} | {f.negatives:,} | {f.false_positives:,} | "
            f"{pct(f.fpr)} ({pct(f.lo)}–{pct(f.hi)}) |"
            for f in s.subgroup_fpr
        ),
        "",
        f"Generated from `artefacts/summary.json` (seed {s.manifest.seed}, policy "
        f"{s.manifest.policy_version}, {s.manifest.n_items:,} reported items).",
    ]
    return "\n".join(lines)


def update_readme(readme: Path, summary: Summary) -> None:
    text = readme.read_text(encoding="utf-8")
    if START not in text or END not in text:
        raise ValueError(f"{readme} has no {START} ... {END} block")
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    readme.write_text(f"{head}{START}\n{results_markdown(summary)}\n{END}{tail}", encoding="utf-8")
