"""Classifier signals: TF-IDF + logistic regression, one model per policy clause.

These play the part of the platform's automated signals. They are trained on the
CivilComments train split and scored on the test split, so the queue never sees a
model that was fitted on its own items.
"""

# scikit-learn ships no type stubs; strict mode would flag every call as unknown
# pyright: basic

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import polars as pl
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

LABEL_THRESHOLD = 0.5  # a crowd fraction at or above this counts as a violation


def signal_column(attribute: str) -> str:
    return f"signal_{attribute}"


def train_and_score(
    train: pl.DataFrame,
    score: pl.DataFrame,
    attributes: Sequence[str],
    *,
    n_train: int = 80_000,
    seed: int = 0,
) -> pl.DataFrame:
    """Return ``score`` with one ``signal_<attribute>`` probability column per attribute."""
    if train.is_empty() or score.is_empty():
        raise ValueError("train and score frames must not be empty")
    sample = train.sample(min(n_train, train.height), seed=seed, shuffle=True)
    vectorizer = TfidfVectorizer(
        min_df=3,
        max_features=50_000,
        ngram_range=(1, 2),
        sublinear_tf=True,
        dtype=np.float32,  # pyright: ignore[reportArgumentType]
    )
    x_train = vectorizer.fit_transform(sample["comment_text"].to_list())
    x_score = vectorizer.transform(score["comment_text"].to_list())
    columns: list[pl.Series] = []
    for attribute in attributes:
        y = (sample[attribute] >= LABEL_THRESHOLD).to_numpy()
        if y.all() or not y.any():
            raise ValueError(f"'{attribute}' has a single class in the training sample")
        model = LogisticRegression(C=4.0, max_iter=300, class_weight="balanced")
        model.fit(x_train, y)
        probs = model.predict_proba(x_score)[:, 1].astype(np.float32)
        columns.append(pl.Series(signal_column(attribute), probs))
    return score.with_columns(columns)
