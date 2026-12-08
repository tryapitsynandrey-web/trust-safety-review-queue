"""A bounded policy assistant. It suggests; a person decides.

The mock below reads the classifier signals and the policy. It always cites the
clauses it relies on and escalates when it is unsure or when two clauses of the same
severity call for different actions. A real LLM client is not part of v1.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from triagedesk.audit import Action
from triagedesk.policy.schema import Policy
from triagedesk.queue.triage import fired_clauses

CONFIDENCE_FLOOR = 0.7


@dataclass(frozen=True)
class Suggestion:
    action: Action
    clause_ids: tuple[str, ...]
    confidence: float
    escalate: bool
    reason: str


def suggest(policy: Policy, signals: Mapping[str, float]) -> Suggestion:
    fired = fired_clauses(policy, signals)
    if not fired:
        top = max((signals.get(c.attribute, 0.0) for c in policy.clauses), default=0.0)
        confidence = 1.0 - top
        action: Action = "no_action"
        cited: tuple[str, ...] = ()
        reason = "no clause signal reaches the policy threshold"
        conflict = False
    else:
        lead = fired[0]
        confidence = signals.get(lead.attribute, 0.0)
        action = lead.action
        same = [c for c in fired if c.severity == lead.severity]
        conflict = len({c.action for c in same}) > 1
        cited = tuple(c.id for c in same)
        reason = f"{lead.id} ({lead.title}) signal {confidence:.2f}"
    for clause_id in cited:
        policy.clause(clause_id)  # raises if the citation is not in this policy version
    escalate = conflict or confidence < CONFIDENCE_FLOOR
    if conflict:
        reason += "; clauses of equal severity disagree on the action"
    elif escalate:
        reason += f"; confidence below {CONFIDENCE_FLOOR}"
    return Suggestion(action, cited, round(confidence, 3), escalate, reason)
