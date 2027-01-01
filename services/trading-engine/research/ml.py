"""Tiny logistic classifier with purged labels and Platt calibration.

Training is offline. Runtime only needs coefficients stored as JSON, which
keeps the DigitalOcean 0.5 GB engine free of sklearn/LightGBM.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any

import numpy as np
import pandas as pd

from research.indicators import add_research_features

FEATURE_COLUMNS = [
    "ret5",
    "ret20",
    "ret60",
    "ret120",
    "vol20",
    "vol60",
    "dist_sma50",
    "dist_sma200",
    "atr_pct",
    "volume_z20",
    "rsi14",
]


def _sigmoid(values: np.ndarray) -> np.ndarray:
    clipped = np.clip(values, -30, 30)
    return 1.0 / (1.0 + np.exp(-clipped))


@dataclass
class LogisticModel:
    weights: list[float]
    bias: float
    mean: list[float]
    scale: list[float]
    platt_a: float = 1.0
    platt_b: float = 0.0
    horizon: int = 10
    l2: float = 1.0
    feature_columns: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["feature_columns"] = self.feature_columns or FEATURE_COLUMNS
        return payload

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "LogisticModel":
        return cls(
            weights=list(payload["weights"]),
            bias=float(payload["bias"]),
            mean=list(payload["mean"]),
            scale=list(payload["scale"]),
            platt_a=float(payload.get("platt_a", 1.0)),
            platt_b=float(payload.get("platt_b", 0.0)),
            horizon=int(payload.get("horizon", 10)),
            l2=float(payload.get("l2", 1.0)),
            feature_columns=list(payload.get("feature_columns") or FEATURE_COLUMNS),
        )

    def _matrix(self, frame: pd.DataFrame) -> np.ndarray:
        cols = self.feature_columns or FEATURE_COLUMNS
        raw = frame[cols].to_numpy(dtype=float)
        mean = np.asarray(self.mean, dtype=float)
        scale = np.asarray(self.scale, dtype=float)
        scale = np.where(scale == 0, 1.0, scale)
        return (raw - mean) / scale

    def decision_score(self, frame: pd.DataFrame) -> np.ndarray:
        matrix = self._matrix(frame)
        weights = np.asarray(self.weights, dtype=float)
        return matrix @ weights + self.bias

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        scores = self.decision_score(frame)
        calibrated = self.platt_a * scores + self.platt_b
        return _sigmoid(calibrated)


def make_labels(
    close: pd.Series,
    horizon: int,
    cost_hurdle: float,
) -> pd.Series:
    future = close.shift(-horizon) / close - 1.0
    labels = (future > cost_hurdle).astype(float)
    labels[future.isna()] = np.nan
    return labels


def _standardise(matrix: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    mean = np.nanmean(matrix, axis=0)
    scale = np.nanstd(matrix, axis=0)
    scale = np.where(scale == 0, 1.0, scale)
    return (matrix - mean) / scale, mean, scale


def fit_logistic(
    features: pd.DataFrame,
    labels: pd.Series,
    l2: float = 1.0,
    steps: int = 400,
    lr: float = 0.1,
) -> tuple[np.ndarray, float, np.ndarray, np.ndarray]:
    aligned = features.join(labels.rename("label"), how="inner").dropna()
    if aligned.empty:
        raise ValueError("No labelled rows available for logistic fit.")
    matrix = aligned[features.columns].to_numpy(dtype=float)
    target = aligned["label"].to_numpy(dtype=float)
    scaled, mean, scale = _standardise(matrix)
    weights = np.zeros(scaled.shape[1], dtype=float)
    bias = 0.0
    n = len(target)
    for _ in range(steps):
        logits = scaled @ weights + bias
        probs = _sigmoid(logits)
        error = probs - target
        grad_w = (scaled.T @ error) / n + l2 * weights
        grad_b = float(error.mean())
        weights -= lr * grad_w
        bias -= lr * grad_b
    return weights, bias, mean, scale


def fit_platt(scores: np.ndarray, labels: np.ndarray, steps: int = 300, lr: float = 0.05) -> tuple[float, float]:
    a = 1.0
    b = 0.0
    if len(scores) < 10:
        return a, b
    for _ in range(steps):
        probs = _sigmoid(a * scores + b)
        error = probs - labels
        a -= lr * float(np.mean(error * scores))
        b -= lr * float(np.mean(error))
    return float(a), float(b)


def purged_train_mask(index: pd.DatetimeIndex, train_end: pd.Timestamp, horizon: int) -> np.ndarray:
    # Drop training rows whose label window would leak into the test period.
    cutoff = train_end - pd.Timedelta(days=horizon)
    return np.asarray(index <= cutoff)


def train_forecast_model(
    frame: pd.DataFrame,
    train_end: str | pd.Timestamp,
    horizon: int = 10,
    l2: float = 1.0,
    cost_hurdle: float = 0.0,
    calibration_fraction: float = 0.2,
) -> LogisticModel:
    featured = add_research_features(frame)
    labels = make_labels(featured["close"], horizon=horizon, cost_hurdle=cost_hurdle)
    train_end_ts = pd.Timestamp(train_end, tz="UTC") if not isinstance(train_end, pd.Timestamp) else train_end
    mask = purged_train_mask(featured.index, train_end_ts, horizon)
    train = featured.loc[mask, FEATURE_COLUMNS].copy()
    y = labels.loc[mask]
    usable = train.join(y.rename("label")).dropna()
    if len(usable) < 80:
        raise ValueError("Not enough purged training rows for the forecast model.")

    split = int(len(usable) * (1 - calibration_fraction))
    split = max(split, 50)
    fit_part = usable.iloc[:split]
    calib_part = usable.iloc[split:]
    weights, bias, mean, scale = fit_logistic(
        fit_part[FEATURE_COLUMNS],
        fit_part["label"],
        l2=l2,
    )
    model = LogisticModel(
        weights=weights.tolist(),
        bias=float(bias),
        mean=mean.tolist(),
        scale=scale.tolist(),
        horizon=horizon,
        l2=l2,
        feature_columns=FEATURE_COLUMNS,
    )
    if len(calib_part) >= 20:
        scores = model.decision_score(calib_part[FEATURE_COLUMNS])
        a, b = fit_platt(scores, calib_part["label"].to_numpy(dtype=float))
        model.platt_a = a
        model.platt_b = b
    return model


def probability_series(frame: pd.DataFrame, model: LogisticModel) -> pd.Series:
    featured = add_research_features(frame)
    cols = model.feature_columns or FEATURE_COLUMNS
    valid = featured[cols].dropna()
    probs = pd.Series(np.nan, index=featured.index, dtype=float)
    if not valid.empty:
        probs.loc[valid.index] = model.predict_proba(valid)
    return probs
