"""The JSON the static review console embeds. The page itself holds no queue logic."""

from __future__ import annotations

from typing import Any

import polars as pl

from triagedesk.model import signal_column
from triagedesk.policy.schema import HIGH_SEVERITY, Policy

PER_QUEUE = {"urgent": 30, "specialist": 30, "standard": 50, "auto_close": 10}


def console_payload(items: pl.DataFrame, policy: Policy, seed: int = 0) -> dict[str, Any]:
    """A seeded sample per queue, ordered as a reviewer would see it: highest priority first."""
    attrs = [c.attribute for c in policy.clauses]
    parts = [
        items.filter(pl.col("queue") == q).sample(
            min(n, items.filter(pl.col("queue") == q).height), seed=seed
        )
        for q, n in PER_QUEUE.items()
    ]
    sample = pl.concat(parts).sort(["priority", "item_id"], descending=[True, False])
    cards: list[dict[str, Any]] = []
    for r in sample.iter_rows(named=True):
        cards.append(
            {
                "item_id": r["item_id"],
                "text": r["comment_text"],
                "queue": r["queue"],
                "severity": r["severity"],
                "high_severity": r["severity"] >= HIGH_SEVERITY,
                "priority": round(r["priority"], 1),
                "reports": r["reports"],
                "reach": r["reach"],
                "arrival": r["arrival"].isoformat(timespec="minutes"),
                "signals": {a: round(r[signal_column(a)], 3) for a in attrs},
                "clause_ids": [c for c in r["clause_ids"].split(",") if c],
                "assistant": {
                    "action": r["assistant_action"],
                    "clause_ids": [c for c in r["assistant_clauses"].split(",") if c],
                    "confidence": r["assistant_confidence"],
                    "escalate": r["assistant_escalate"],
                },
                "simulated_decision": r["action"],
            }
        )
    return {
        "policy": {
            "version": policy.version,
            "signal_threshold": policy.signal_threshold,
            "clauses": [c.model_dump() for c in policy.clauses],
        },
        "items": cards,
    }
