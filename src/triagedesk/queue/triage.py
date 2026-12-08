"""Turn classifier signals and report metadata into severity, priority and a route."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from triagedesk.policy.schema import HIGH_SEVERITY, Clause, Policy, Route

AGE_CAP_HOURS = 48.0


@dataclass(frozen=True)
class Triage:
    severity: int
    max_signal: float
    clause_ids: tuple[str, ...]
    route: Route
    base_priority: float


def fired_clauses(policy: Policy, signals: Mapping[str, float]) -> list[Clause]:
    """Clauses whose signal reaches the policy threshold, most severe first."""
    hits = [c for c in policy.clauses if signals.get(c.attribute, 0.0) >= policy.signal_threshold]
    return sorted(hits, key=lambda c: (-c.severity, -signals.get(c.attribute, 0.0), c.id))


def priority(severity: int, signal: float, reports: int, reach: int, hours_waiting: float) -> float:
    """Higher is reviewed sooner.

    Severity carries the most weight; waiting time adds up to 96 points over 48 hours so
    that low-severity items are not starved forever.
    """
    if severity < 0 or reports < 1 or reach < 0 or hours_waiting < 0:
        raise ValueError("severity, reach and waiting time must be >= 0 and reports >= 1")
    return (
        100.0 * severity
        + 30.0 * signal
        + 10.0 * math.log2(min(reports, 16))
        + 5.0 * math.log10(1 + reach)
        + 2.0 * min(hours_waiting, AGE_CAP_HOURS)
    )


def route(policy: Policy, severity: int, signal: float, reports: int) -> Route:
    for rule in policy.rules:
        if rule.when.holds(severity, signal, reports):
            chosen = rule.route
            break
    else:
        chosen = "standard"
    if chosen == "auto_close" and severity >= HIGH_SEVERITY:
        # the policy validator should make this impossible; never act on it silently
        raise RuntimeError(
            f"policy {policy.version} tried to auto-close a severity {severity} item"
        )
    return chosen


def triage(policy: Policy, signals: Mapping[str, float], reports: int, reach: int) -> Triage:
    clauses = fired_clauses(policy, signals)
    severity = clauses[0].severity if clauses else 0
    max_signal = max((signals.get(c.attribute, 0.0) for c in policy.clauses), default=0.0)
    return Triage(
        severity=severity,
        max_signal=max_signal,
        clause_ids=tuple(c.id for c in clauses),
        route=route(policy, severity, max_signal, reports),
        base_priority=priority(severity, max_signal, reports, reach, 0.0),
    )
