"""Low-turnover candidate strategies and ML/trend combination rules."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import numpy as np
import pandas as pd

from research.indicators import add_research_features
from research.ml import LogisticModel, probability_series

SignalFn = Callable[[pd.DataFrame, int, dict[str, Any]], dict[str, Any]]


def _ready(history: pd.DataFrame, columns: list[str]) -> bool:
    last = history.iloc[-1]
    return all(pd.notna(last.get(col)) for col in columns)


def _atr_stop(history: pd.DataFrame, state: dict[str, Any], multiple: float) -> float | None:
    last = history.iloc[-1]
    atr = last.get("atr14")
    if pd.isna(atr):
        return None
    peak = float(state.get("peak_price") or last["close"])
    peak = max(peak, float(last["high"]))
    return float(peak - multiple * float(atr))


@dataclass
class TrendParams:
    sma_fast: int = 50
    sma_slow: int = 200
    atr_mult: float = 3.0
    vol_cap: float = 1.20


def make_trend_signal(params: TrendParams) -> SignalFn:
    fast_col = f"sma{params.sma_fast}" if params.sma_fast in {20, 50, 100, 200} else None

    def signal(history: pd.DataFrame, i: int, state: dict[str, Any]) -> dict[str, Any]:
        featured = history if "sma200" in history.columns else add_research_features(history)
        last = featured.iloc[-1]
        close = float(last["close"])
        slow = last["sma200"] if params.sma_slow == 200 else last.get("sma100")
        fast = last["sma50"] if params.sma_fast == 50 else last.get("sma20")
        if params.sma_fast == 20:
            fast = last.get("sma20")
        if params.sma_slow == 100:
            slow = last.get("sma100")
        if pd.isna(fast) or pd.isna(slow) or pd.isna(last.get("atr14")):
            return {"target_exposure": 0.0, "reason": "warmup"}
        vol = last.get("vol20")
        regime_ok = close > float(slow) and float(fast) > float(slow)
        vol_ok = pd.isna(vol) or float(vol) <= params.vol_cap
        in_position = float(state.get("quantity") or 0) > 0
        stop = _atr_stop(featured, state, params.atr_mult)
        # Low-turnover hysteresis: enter on the dual-MA regime, stay in until
        # the slow average breaks or the ATR trail is hit by the backtester.
        if regime_ok and vol_ok:
            strength = min(1.0, max(0.0, (close / float(slow) - 1.0) / 0.15))
            return {
                "target_exposure": 1.0,
                "stop": stop,
                "reason": "trend_regime_long",
                "score": 0.55 + 0.45 * strength,
            }
        if in_position and close > float(slow) and vol_ok:
            return {
                "target_exposure": 1.0,
                "stop": stop,
                "reason": "trend_hold",
                "score": 0.52,
            }
        return {"target_exposure": 0.0, "reason": "trend_stand_aside", "score": 0.35}

    signal.params = params  # type: ignore[attr-defined]
    return signal


@dataclass
class TsmomParams:
    lookback: int = 120
    vol_target: float = 0.20
    sma_regime: int = 200


def make_tsmom_signal(params: TsmomParams) -> SignalFn:
    ret_col = {60: "ret60", 120: "ret120", 20: "ret20"}.get(params.lookback, "ret120")

    def signal(history: pd.DataFrame, i: int, state: dict[str, Any]) -> dict[str, Any]:
        featured = history if ret_col in history.columns else add_research_features(history)
        last = featured.iloc[-1]
        momentum = last.get(ret_col)
        regime = last.get("sma200")
        vol = last.get("vol20")
        if pd.isna(momentum) or pd.isna(regime) or pd.isna(vol) or float(vol) <= 0:
            return {"target_exposure": 0.0, "reason": "warmup"}
        if float(last["close"]) > float(regime) and float(momentum) > 0:
            # Binary exposure: daily vol resizing would churn through 1.2% fees.
            return {
                "target_exposure": 1.0,
                "stop": _atr_stop(featured, state, 3.0),
                "reason": "tsmom_long",
                "score": min(0.95, 0.55 + float(momentum)),
            }
        return {"target_exposure": 0.0, "reason": "tsmom_flat", "score": 0.4}

    return signal


@dataclass
class DonchianParams:
    entry: int = 55
    exit: int = 20
    atr_mult: float = 3.0


def make_donchian_signal(params: DonchianParams) -> SignalFn:
    high_col = "donchian55_high" if params.entry == 55 else "donchian20_high"
    low_col = "donchian20_low" if params.exit == 20 else "donchian10_low"

    def signal(history: pd.DataFrame, i: int, state: dict[str, Any]) -> dict[str, Any]:
        featured = history if high_col in history.columns else add_research_features(history)
        last = featured.iloc[-1]
        if pd.isna(last.get(high_col)) or pd.isna(last.get("sma200")):
            return {"target_exposure": 0.0, "reason": "warmup"}
        close = float(last["close"])
        in_position = float(state.get("quantity") or 0) > 0
        regime_ok = close > float(last["sma200"])
        if (not in_position) and regime_ok and close > float(last[high_col]):
            return {
                "target_exposure": 1.0,
                "stop": _atr_stop(featured, state, params.atr_mult),
                "reason": "donchian_breakout",
                "score": 0.7,
            }
        if in_position and pd.notna(last.get(low_col)) and close < float(last[low_col]):
            return {"target_exposure": 0.0, "reason": "donchian_exit", "score": 0.3}
        if in_position and regime_ok:
            return {
                "target_exposure": 1.0,
                "stop": _atr_stop(featured, state, params.atr_mult),
                "reason": "donchian_hold",
                "score": 0.6,
            }
        return {"target_exposure": 0.0, "reason": "donchian_flat", "score": 0.4}

    return signal


def make_mean_reversion_signal() -> SignalFn:
    def signal(history: pd.DataFrame, i: int, state: dict[str, Any]) -> dict[str, Any]:
        featured = history if "rsi14" in history.columns else add_research_features(history)
        last = featured.iloc[-1]
        if pd.isna(last.get("sma200")) or pd.isna(last.get("vol20")) or pd.isna(last.get("rsi14")):
            return {"target_exposure": 0.0, "reason": "warmup"}
        close = float(last["close"])
        dist = abs(close / float(last["sma200"]) - 1.0)
        vol = float(last["vol20"])
        rsi = float(last["rsi14"])
        in_position = float(state.get("quantity") or 0) > 0
        range_regime = dist < 0.05 and vol < 0.70
        if range_regime and rsi < 32:
            return {"target_exposure": 0.6, "reason": "range_reversion_buy", "score": 0.58}
        if in_position and (rsi > 52 or not range_regime):
            return {"target_exposure": 0.0, "reason": "range_reversion_exit", "score": 0.4}
        if in_position:
            return {"target_exposure": 0.6, "reason": "range_reversion_hold", "score": 0.5}
        return {"target_exposure": 0.0, "reason": "range_stand_aside", "score": 0.45}

    return signal


def make_ml_signal(
    probabilities: pd.Series,
    threshold: float = 0.58,
    max_exposure: float = 1.0,
) -> SignalFn:
    def signal(history: pd.DataFrame, i: int, state: dict[str, Any]) -> dict[str, Any]:
        ts = history.index[-1]
        prob = probabilities.reindex(history.index).iloc[-1] if ts in probabilities.index or True else np.nan
        if ts in probabilities.index:
            prob = probabilities.loc[ts]
        if pd.isna(prob):
            return {"target_exposure": 0.0, "reason": "ml_warmup"}
        prob = float(prob)
        in_position = float(state.get("quantity") or 0) > 0
        exit_threshold = max(0.0, threshold - 0.03)
        if prob >= threshold or (in_position and prob >= exit_threshold):
            size = min(max_exposure, max(0.25, (prob - 0.5) * 2.0)) if prob >= 0.5 else 0.25
            return {
                "target_exposure": min(max_exposure, size),
                "reason": "ml_long",
                "score": prob,
                "probability": prob,
            }
        return {
            "target_exposure": 0.0,
            "reason": "ml_flat",
            "score": prob,
            "probability": prob,
        }

    return signal


def make_gated_signal(ml_signal: SignalFn, trend_signal: SignalFn) -> SignalFn:
    """Forecast proposes; trend/regime must confirm."""

    def signal(history: pd.DataFrame, i: int, state: dict[str, Any]) -> dict[str, Any]:
        forecast = ml_signal(history, i, state)
        reactive = trend_signal(history, i, state)
        ml_long = float(forecast.get("target_exposure") or 0) > 0
        trend_long = float(reactive.get("target_exposure") or 0) > 0
        if ml_long and trend_long:
            return {
                "target_exposure": min(
                    float(forecast["target_exposure"]),
                    float(reactive["target_exposure"]),
                ),
                "stop": reactive.get("stop"),
                "reason": "gate_confirmed",
                "score": min(float(forecast.get("score") or 0), float(reactive.get("score") or 0)),
            }
        return {"target_exposure": 0.0, "reason": "gate_rejected", "score": 0.4}

    return signal


def fit_blend_weight(
    ml_scores: pd.Series,
    trend_scores: pd.Series,
    future_returns: pd.Series,
) -> float:
    """Choose the ML weight on the training fold only."""
    aligned = pd.concat(
        [ml_scores.rename("ml"), trend_scores.rename("trend"), future_returns.rename("fwd")],
        axis=1,
    ).dropna()
    if aligned.empty:
        return 0.5
    best_weight = 0.5
    best_value = -1e9
    for weight in np.linspace(0.0, 1.0, 11):
        blended = weight * aligned["ml"] + (1 - weight) * aligned["trend"]
        signal = (blended >= 0.55).astype(float)
        value = float((signal.shift(1).fillna(0) * aligned["fwd"]).mean())
        if value > best_value:
            best_value = value
            best_weight = float(weight)
    return best_weight


def make_blend_signal(
    probabilities: pd.Series,
    trend_signal: SignalFn,
    ml_weight: float,
    threshold: float = 0.55,
) -> SignalFn:
    def signal(history: pd.DataFrame, i: int, state: dict[str, Any]) -> dict[str, Any]:
        ts = history.index[-1]
        prob = float(probabilities.loc[ts]) if ts in probabilities.index and pd.notna(probabilities.loc[ts]) else np.nan
        reactive = trend_signal(history, i, state)
        trend_score = float(reactive.get("score") or 0.0)
        if pd.isna(prob):
            return {"target_exposure": 0.0, "reason": "blend_warmup"}
        blended = ml_weight * prob + (1 - ml_weight) * trend_score
        if blended >= threshold and float(reactive.get("target_exposure") or 0) >= 0:
            exposure = 1.0 if float(reactive.get("target_exposure") or 0) > 0 or prob >= 0.6 else 0.0
            if blended >= threshold:
                exposure = min(1.0, max(0.0, (blended - 0.5) * 2))
            return {
                "target_exposure": exposure,
                "stop": reactive.get("stop"),
                "reason": "blend_long",
                "score": blended,
            }
        return {"target_exposure": 0.0, "reason": "blend_flat", "score": blended}

    return signal


def make_division_signal(
    probabilities: pd.Series,
    threshold: float = 0.58,
    atr_mult: float = 3.0,
) -> SignalFn:
    """Forecast owns entry and size; reactive layer owns exits and stand-aside."""

    def signal(history: pd.DataFrame, i: int, state: dict[str, Any]) -> dict[str, Any]:
        featured = history if "sma200" in history.columns else add_research_features(history)
        last = featured.iloc[-1]
        ts = history.index[-1]
        prob = float(probabilities.loc[ts]) if ts in probabilities.index and pd.notna(probabilities.loc[ts]) else np.nan
        in_position = float(state.get("quantity") or 0) > 0
        if pd.isna(last.get("sma200")) or pd.isna(last.get("sma50")) or pd.isna(last.get("vol20")):
            return {"target_exposure": 0.0, "reason": "division_warmup"}

        close = float(last["close"])
        regime_ok = close > float(last["sma200"])
        vol_ok = float(last["vol20"]) <= 1.20
        momentum_ok = close > float(last["sma50"])
        stop = _atr_stop(featured, state, atr_mult)

        if not regime_ok or not vol_ok:
            return {"target_exposure": 0.0, "reason": "division_stand_aside", "score": 0.3}

        if in_position:
            if not momentum_ok:
                return {"target_exposure": 0.0, "reason": "division_momentum_break", "score": 0.35}
            size = 1.0 if pd.isna(prob) else min(1.0, max(0.25, (float(prob) - 0.5) * 2))
            return {
                "target_exposure": size,
                "stop": stop,
                "reason": "division_hold",
                "score": 0.5 if pd.isna(prob) else float(prob),
            }

        if pd.isna(prob) or float(prob) < threshold:
            return {"target_exposure": 0.0, "reason": "division_no_entry", "score": 0.4}

        size = min(1.0, max(0.0, (float(prob) - 0.5) * 2.0))
        return {
            "target_exposure": size,
            "stop": stop,
            "reason": "division_entry",
            "score": float(prob),
        }

    return signal


def attach_features(frame: pd.DataFrame) -> pd.DataFrame:
    return add_research_features(frame)
