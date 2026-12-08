"""Checks on the real pinned release; run with `make test-data` after `make demo`."""

from pathlib import Path

import pytest

from triagedesk.data import load_comments
from triagedesk.pipeline import read_summary

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.data


def test_release_has_the_documented_shape() -> None:
    try:
        df = load_comments(ROOT / "data/cache")
    except FileNotFoundError as exc:
        pytest.skip(str(exc))
    assert df.height == 448_000
    counts = dict(df["split"].value_counts().iter_rows())
    assert counts == {"train": 269_038, "val": 45_180, "test": 133_782}


def test_summary_matches_the_pinned_run() -> None:
    path = ROOT / "artefacts/summary.json"
    if not path.is_file():
        pytest.skip("no summary; run `make demo`")
    s = read_summary(path)
    assert s.manifest.n_scored == 133_782
    fpr = {f.subgroup: f.fpr for f in s.subgroup_fpr}
    # the known Civil Comments pattern: identity mentions draw more false positives
    assert fpr["any identity"] > fpr["no identity"]
    assert s.week.decided + s.week.unresolved == s.manifest.n_items
