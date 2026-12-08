from triagedesk.assistant import CONFIDENCE_FLOOR, suggest
from triagedesk.data import ATTRIBUTES
from triagedesk.policy import Policy


def sig(**kw: float) -> dict[str, float]:
    return {a: kw.get(a, 0.0) for a in ATTRIBUTES}


def test_confident_suggestion_cites_the_most_severe_clause(policy: Policy) -> None:
    s = suggest(policy, sig(threat=0.95, toxicity=0.9))
    assert (s.action, s.clause_ids, s.escalate) == ("remove", ("TH-1",), False)
    assert all(policy.clause(c) for c in s.clause_ids)


def test_low_confidence_escalates(policy: Policy) -> None:
    s = suggest(policy, sig(insult=CONFIDENCE_FLOOR - 0.05))
    assert s.escalate
    assert "confidence below" in s.reason


def test_no_signal_suggests_no_action_without_citations(policy: Policy) -> None:
    s = suggest(policy, sig(toxicity=0.1))
    assert (s.action, s.clause_ids, s.escalate) == ("no_action", (), False)


def test_equal_severity_clauses_with_different_actions_escalate(policy: Policy) -> None:
    clauses = [
        c.model_copy(update={"severity": 2}) if c.id == "OB-1" else c for c in policy.clauses
    ]
    p = policy.model_copy(update={"clauses": tuple(clauses)})
    s = suggest(p, sig(obscene=0.95, insult=0.9))
    assert s.escalate and "disagree" in s.reason
    assert set(s.clause_ids) == {"OB-1", "HR-1"}
