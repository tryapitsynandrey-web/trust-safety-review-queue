import polars as pl
import pytest

from triagedesk.policy import Policy
from triagedesk.simulate import WEEK_START, Config, Reviewer, review, sample_week, simulate

CFG = Config(n_items=600, seed=3)


@pytest.fixture(scope="module")
def week(scored: pl.DataFrame, policy: Policy) -> pl.DataFrame:
    return sample_week(scored, policy, CFG)


def test_same_seed_gives_identical_output(scored: pl.DataFrame, policy: Policy) -> None:
    a = simulate(sample_week(scored, policy, CFG), policy, CFG, "priority")
    b = simulate(sample_week(scored, policy, CFG), policy, CFG, "priority")
    assert a.items.equals(b.items)
    assert a.events == b.events


def test_orders_share_arrivals_and_routes(week: pl.DataFrame, policy: Policy) -> None:
    p = simulate(week, policy, CFG, "priority").items
    f = simulate(week, policy, CFG, "fifo").items
    cols = ["item_id", "arrival", "queue", "severity"]
    assert p.select(cols).equals(f.select(cols))


def test_no_high_severity_item_is_auto_closed(week: pl.DataFrame, policy: Policy) -> None:
    items = simulate(week, policy, CFG, "priority").items
    assert items.filter((pl.col("queue") == "auto_close") & (pl.col("severity") >= 3)).is_empty()


def test_decisions_follow_arrival_and_respect_skills(week: pl.DataFrame, policy: Policy) -> None:
    items = simulate(week, policy, CFG, "priority").items.filter(pl.col("decided_at").is_not_null())
    assert (items["decided_at"] >= items["arrival"]).all()
    specialist = items.filter(pl.col("queue") == "specialist")
    assert specialist["reviewer"].str.starts_with("spc-").all()


def test_every_item_is_reported_then_routed(week: pl.DataFrame, policy: Policy) -> None:
    r = simulate(week, policy, CFG, "priority")
    kinds: dict[int, list[str]] = {}
    for e in r.events:
        kinds.setdefault(e.item_id, []).append(e.kind)
    assert len(kinds) == week.height
    assert all(k[:2] == ["reported", "routed"] for k in kinds.values())
    assert all(e.ts >= WEEK_START for e in r.events)


def test_sample_rejects_more_items_than_available(scored: pl.DataFrame, policy: Policy) -> None:
    with pytest.raises(ValueError, match="only"):
        sample_week(scored, policy, Config(n_items=scored.height + 1))


def test_review_is_right_unless_the_error_draw_hits() -> None:
    assert review("remove", 0.0, 0.05, 0.5, 0.0) == "remove"
    assert review("remove", 0.0, 0.05, 0.01, 0.0) == "label"
    assert review("remove", 0.0, 0.05, 0.01, 0.99) == "no_action"
    # a split crowd raises the error probability by up to 0.25
    assert review("remove", 1.0, 0.05, 0.2, 0.0) != "remove"


def test_shift_bounds() -> None:
    r = Reviewer("x", False, 0.0, (16, 24))
    assert r.on_shift(16 * 60) and r.on_shift(23 * 60 + 59)
    assert not r.on_shift(24 * 60) and not r.on_shift(15 * 60 + 59)


def test_single_reviewer_rota_skips_qa_instead_of_crashing(
    week: pl.DataFrame, policy: Policy
) -> None:
    solo = Config(n_items=600, seed=3, qa_share=1.0, rota=(Reviewer("solo", True, 0.0, (0, 24)),))
    result = simulate(week, policy, solo, "priority")
    assert result.qa.height == 0
    assert result.items["decided_at"].drop_nulls().len() > 0
