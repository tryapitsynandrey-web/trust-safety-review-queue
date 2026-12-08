"""Known-answer tests: tiny frames where every KPI can be checked by hand."""

from datetime import datetime, timedelta

import polars as pl
import pytest

from triagedesk.analytics.kpis import subgroup_fpr, week_kpis
from triagedesk.data import IDENTITIES
from triagedesk.model import signal_column
from triagedesk.policy import Policy

T0 = datetime(2026, 11, 30)
END = T0 + timedelta(days=7)


def h(n: float) -> datetime:
    return T0 + timedelta(hours=n)


def items_frame() -> pl.DataFrame:
    rows = [
        # queue, arrival, decided, action, truth, assistant, overturned
        ("urgent", h(0), h(2), "remove", "remove", "remove", False),  # met (2 <= 4)
        ("urgent", h(1), h(9), "remove", "label", "remove", True),  # missed (8 > 4)
        ("urgent", h(160), None, None, "remove", "remove", None),  # open, 8 h old: breach
        ("standard", h(10), h(20), "label", "label", "label", None),  # met
        ("standard", h(166), None, None, "label", "no_action", None),  # open 2 h: excluded
        ("auto_close", h(5), h(5), "no_action", "no_action", "no_action", None),
    ]
    return pl.DataFrame(
        [
            {
                "item_id": i,
                "queue": q,
                "arrival": a,
                "decided_at": d,
                "action": act,
                "truth": t,
                "assistant_action": s,
                "assistant_escalate": i % 2 == 0,
                "overturned": o,
                "reviewer": "system" if q == "auto_close" else "rev-01",
            }
            for i, (q, a, d, act, t, s, o) in enumerate(rows)
        ],
        schema_overrides={
            "decided_at": pl.Datetime("us"),
            "action": pl.String,
            "overturned": pl.Boolean,
        },
    )


def qa_frame() -> pl.DataFrame:
    # 4 pairs, 3 agree; first: r r l l, second: r r l r -> po 0.75, pe 0.5*0.75+0.5*0.25 = 0.5
    return pl.DataFrame(
        {
            "first": ["remove", "remove", "label", "label"],
            "second": ["remove", "remove", "label", "remove"],
        }
    )


def test_sla_counts_breaches_and_excludes_unknown_open_items(policy: Policy) -> None:
    k = week_kpis(items_frame(), qa_frame(), policy, T0, END)
    sla = {q.queue: q for q in k.sla}
    assert (sla["urgent"].eligible, sla["urgent"].met, sla["urgent"].open_at_week_end) == (3, 1, 1)
    assert sla["urgent"].attainment == pytest.approx(1 / 3)
    assert (sla["standard"].eligible, sla["standard"].met) == (1, 1)
    assert "auto_close" not in sla


def test_kappa_matches_hand_calculation(policy: Policy) -> None:
    k = week_kpis(items_frame(), qa_frame(), policy, T0, END).reviewer_kappa
    assert (k.n, k.po, k.pe) == (4, pytest.approx(0.75), pytest.approx(0.5))
    assert k.kappa == pytest.approx(0.5)


def test_overturn_rate_and_interval(policy: Policy) -> None:
    o = week_kpis(items_frame(), qa_frame(), policy, T0, END).overturn
    assert (o.appeals_decided, o.overturned) == (2, 1)
    assert o.rate == pytest.approx(0.5)
    assert o.lo is not None and o.hi is not None and o.lo < 0.5 < o.hi


def test_backlog_ages_open_items(policy: Policy) -> None:
    b = {x.at: x for x in week_kpis(items_frame(), qa_frame(), policy, T0, END).backlog}
    assert len(b) == 168
    one = b[h(1)]  # item 0 (1 h old) and item 1 (0 h old) are open
    assert (one.under_4h, one.h4_to_24, one.over_24h) == (2, 0, 0)
    assert b[h(8)].h4_to_24 == 1  # item 1, 7 h old
    assert b[h(168)].under_4h == 1 and b[h(168)].h4_to_24 == 1


def test_assistant_agreement(policy: Policy) -> None:
    a = week_kpis(items_frame(), qa_frame(), policy, T0, END).assistant
    # decided human items: 0 (agree), 1 (assistant remove vs truth label), 3 (agree)
    assert a.n == 3
    assert a.agree_with_truth == pytest.approx(2 / 3)


def test_subgroup_fpr_counts_only_non_violating_comments(policy: Policy) -> None:
    attrs = [c.attribute for c in policy.clauses]
    n = 6
    base = {a: [0.0] * n for a in ("severe_toxicity", *attrs)}
    base["toxicity"] = [0.0, 0.0, 0.0, 0.0, 0.9, 0.9]  # last two violate: not negatives
    sig = {signal_column(a): [0.0] * n for a in attrs}
    sig[signal_column("insult")] = [0.8, 0.1, 0.7, 0.1, 0.9, 0.9]
    ids = {g: [0.0] * n for g in IDENTITIES}
    ids["muslim"] = [1.0, 1.0, 0.0, 0.0, 1.0, 0.0]
    ids["identity_any"] = ids["muslim"]
    rows = {r.subgroup: r for r in subgroup_fpr(pl.DataFrame({**base, **sig, **ids}), policy)}
    assert (rows["all comments"].negatives, rows["all comments"].false_positives) == (4, 2)
    assert (rows["muslim"].negatives, rows["muslim"].false_positives) == (2, 1)
    assert (rows["no identity"].negatives, rows["no identity"].false_positives) == (2, 1)
    assert "black" not in rows  # no non-violating comment mentions it
