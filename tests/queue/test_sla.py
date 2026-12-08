from datetime import datetime, timedelta

import pytest

from triagedesk.queue.sla import SLAError, intervals, met

T0 = datetime(2026, 12, 1, 9, 0)


def h(n: float) -> datetime:
    return T0 + timedelta(hours=n)


def test_reopen_starts_a_new_interval() -> None:
    ivs = intervals(
        [(h(0), "reported"), (h(3), "decided"), (h(10), "reopened"), (h(40), "decided")]
    )
    assert [(i.start, i.end) for i in ivs] == [(h(0), h(3)), (h(10), h(40))]
    assert met(ivs[0], 4, h(50)) is True
    assert met(ivs[1], 24, h(50)) is False


def test_repeat_reports_do_not_restart_the_clock() -> None:
    ivs = intervals([(h(0), "reported"), (h(2), "reported"), (h(5), "decided")])
    assert ivs[0].hours(h(99)) == 5


def test_weekend_is_counted_in_full() -> None:
    friday = datetime(2026, 12, 4, 18, 0)
    ivs = intervals([(friday, "reported"), (friday + timedelta(days=3), "decided")])
    assert ivs[0].hours(friday) == 72  # business hours are not modelled


def test_open_interval_is_breached_only_after_target() -> None:
    (iv,) = intervals([(h(0), "reported")])
    assert met(iv, 24, h(10)) is None
    assert met(iv, 24, h(30)) is False


def test_decision_before_report_is_rejected() -> None:
    with pytest.raises(SLAError, match="no open report"):
        intervals([(h(1), "decided"), (h(2), "reported")])


def test_reopen_before_any_decision_is_rejected() -> None:
    with pytest.raises(SLAError, match="re-opened"):
        intervals([(h(0), "reopened")])
