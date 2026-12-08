import pytest
from hypothesis import given
from hypothesis import strategies as st

from triagedesk.data import ATTRIBUTES
from triagedesk.policy import load_policy
from triagedesk.queue.triage import fired_clauses, priority, route, triage

POLICY = load_policy()
signals_st = st.fixed_dictionaries({a: st.floats(0, 1) for a in ATTRIBUTES})
reports_st = st.integers(1, 50)
reach_st = st.integers(0, 10**7)


@given(signals_st, reports_st, reach_st)
def test_high_severity_is_never_auto_closed(
    signals: dict[str, float], reports: int, reach: int
) -> None:
    t = triage(POLICY, signals, reports, reach)
    if t.severity >= 3:
        assert t.route != "auto_close"


@given(signals_st, reports_st, reach_st)
def test_any_signal_at_threshold_blocks_auto_close(
    signals: dict[str, float], reports: int, reach: int
) -> None:
    t = triage(POLICY, signals, reports, reach)
    if t.max_signal >= POLICY.signal_threshold:
        assert t.route != "auto_close"


@given(
    st.integers(0, 3),
    st.floats(0, 1),
    reports_st,
    reach_st,
    st.floats(0, 200),
)
def test_priority_is_monotone_in_severity(
    severity: int, signal: float, reports: int, reach: int, hours: float
) -> None:
    assert priority(severity + 1, signal, reports, reach, hours) > priority(
        severity, signal, reports, reach, hours
    )


def test_priority_rejects_bad_input() -> None:
    with pytest.raises(ValueError):
        priority(1, 0.5, 0, 10, 0)


def _signals(**kw: float) -> dict[str, float]:
    return {a: kw.get(a, 0.0) for a in ATTRIBUTES}


@pytest.mark.parametrize(
    ("signals", "reports", "expected"),
    [
        (_signals(threat=0.9), 1, "urgent"),
        (_signals(identity_attack=0.7, insult=0.8), 1, "specialist"),
        (_signals(insult=0.7), 6, "urgent"),
        (_signals(insult=0.7), 2, "standard"),
        (_signals(toxicity=0.1), 1, "auto_close"),
        (_signals(toxicity=0.1), 2, "standard"),
        (_signals(toxicity=0.3), 1, "standard"),
    ],
)
def test_escalation_matrix(signals: dict[str, float], reports: int, expected: str) -> None:
    t = triage(POLICY, signals, reports, 100)
    assert route(POLICY, t.severity, t.max_signal, reports) == expected
    assert t.route == expected


def test_fired_clauses_are_most_severe_first() -> None:
    fired = fired_clauses(POLICY, _signals(toxicity=0.9, threat=0.6, insult=0.95))
    assert [c.id for c in fired] == ["TH-1", "HR-1", "TX-1"]


@pytest.mark.parametrize(
    ("signal", "reports", "expected"),
    [(0.2, 1, "auto_close"), (0.2001, 1, "standard"), (0.2, 2, "standard")],
)
def test_auto_close_boundary_is_inclusive_at_0_2(
    signal: float, reports: int, expected: str
) -> None:
    assert route(POLICY, 0, signal, reports) == expected
