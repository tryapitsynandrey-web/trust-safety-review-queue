"""A tiny scored frame that looks like the real test split, for offline tests."""

import numpy as np
import polars as pl
import pytest

from triagedesk.data import ATTRIBUTES, IDENTITIES
from triagedesk.model import signal_column
from triagedesk.policy import Policy, load_policy


@pytest.fixture(scope="session")
def policy() -> Policy:
    return load_policy()


@pytest.fixture(scope="session")
def scored(policy: Policy) -> pl.DataFrame:
    rng = np.random.default_rng(42)
    n = 1_500
    labels = {a: rng.beta(0.4, 3.0, n).astype(np.float32) for a in ATTRIBUTES}
    noise = {a: np.clip(labels[a] + rng.normal(0, 0.15, n), 0, 1) for a in ATTRIBUTES}
    return pl.DataFrame(
        {
            "id": np.arange(1, n + 1, dtype=np.int64),
            "comment_text": [f"comment {i}" for i in range(n)],
            "split": ["test"] * n,
            **labels,
            **{g: (rng.random(n) < 0.15).astype(np.float32) for g in IDENTITIES},
            **{
                signal_column(c.attribute): noise[c.attribute].astype(np.float32)
                for c in policy.clauses
            },
        }
    )
