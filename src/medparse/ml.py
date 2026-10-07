# SPDX-License-Identifier: Apache-2.0
"""A small baseline classifier on a synthetic feature table.

The label is a noisy function of the labs. The metrics describe that toy task.
They are not clinical performance.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def simulate_feature_cohort(n: int = 240, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    age = rng.integers(35, 85, n)
    hba1c = np.clip(rng.normal(6.3, 1.15, n), 4.6, 13.0)
    glucose = np.clip(50 + hba1c * 16 + rng.normal(0, 14, n), 60, 320)
    sbp = np.clip(rng.normal(130, 16, n), 90, 190)
    ldl = np.clip(rng.normal(120, 32, n), 40, 260)
    creatinine = np.clip(rng.normal(1.0, 0.28, n), 0.4, 3.5)
    noise = rng.normal(0, 0.55, n)
    risk = (
        0.85 * (hba1c - 6.0)
        + 0.02 * (sbp - 125)
        + 0.006 * (ldl - 110)
        + 0.7 * (creatinine - 1.0)
        + 0.012 * (age - 55)
        + noise
    )
    label = (risk > 0.85).astype(int)
    return pd.DataFrame(
        {
            "age": age,
            "hba1c": np.round(hba1c, 2),
            "glucose": np.round(glucose, 1),
            "sbp": np.round(sbp, 1),
            "ldl": np.round(ldl, 1),
            "creatinine": np.round(creatinine, 2),
            "label": label,
        }
    )


def train_baseline(n: int = 240, seed: int = 0) -> dict:
    """Fit a logistic regression. Requires the ``ml`` extra (scikit-learn)."""

    try:
        from sklearn.linear_model import LogisticRegression
        from sklearn.metrics import accuracy_score, roc_auc_score
        from sklearn.model_selection import train_test_split
        from sklearn.preprocessing import StandardScaler
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("Install the ml extra: pip install 'medparse[ml]'.") from exc

    frame = simulate_feature_cohort(n=n, seed=seed)
    features = ["age", "hba1c", "glucose", "sbp", "ldl", "creatinine"]
    x_train, x_test, y_train, y_test = train_test_split(
        frame[features].to_numpy(),
        frame["label"].to_numpy(),
        test_size=0.3,
        random_state=seed,
        stratify=frame["label"].to_numpy(),
    )
    scaler = StandardScaler()
    model = LogisticRegression(max_iter=500)
    model.fit(scaler.fit_transform(x_train), y_train)
    scores = model.predict_proba(scaler.transform(x_test))[:, 1]
    predicted = (scores >= 0.5).astype(int)
    return {
        "n": int(n),
        "positive_rate": round(float(frame["label"].mean()), 3),
        "accuracy": round(float(accuracy_score(y_test, predicted)), 3),
        "roc_auc": round(float(roc_auc_score(y_test, scores)), 3),
        "features": features,
        "coefficients": {
            name: round(float(coef), 3) for name, coef in zip(features, model.coef_[0], strict=True)
        },
        "note": (
            "Trained on simulate_feature_cohort, a synthetic table. "
            "The label is a noisy risk score, not a diagnosis. "
            "Do not read the AUC as clinical validation."
        ),
    }
