"""Slow long-only uptrend candidates: ride rises, sit in cash otherwise."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from research.indicators import add_research_features, donchian_high, sma
from research.strategies import SignalFn, _atr_stop


def add_uptrend_features(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame if "sma200" in frame.columns else add_research_features(frame)
    out = out.copy()
    weekly = (
        out.resample("W-SUN")
        .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
        .dropna(subset=["close"])
    )
    weekly["weekly_sma"] = sma(weekly["close"], 40)
    # A Sunday label is complete at that Sunday close, then becomes usable the next day.
    completed = weekly[["close", "weekly_sma"]].copy()
    completed.index = completed.index + pd.Timedelta(days=1)
    aligned = completed.reindex(out.index, method="ffill")
    out["weekly_close"] = aligned["close"]
    out["weekly_sma"] = aligned["weekly_sma"]
    out["donchian40_high"] = donchian_high(out["close"], 40)
    out["donchian55_high"] = donchian_high(out["close"], 55)
    return out


def _vol_scale(vol: float | None, target: float | None) -> float:
    if target is None or vol is None or vol <= 0:
        return 1.0
    return float(min(1.0, target / vol))


@dataclass
class RegimeParams:
    sma_slow: int = 200
    sma_fast: int = 50
    atr_mult: float = 4.0
    cooldown_bars: int = 15
    min_hold_bars: int = 10
    vol_target: float | None = None


def make_regime_signal(params: RegimeParams) -> SignalFn:
    slow_col = "sma200" if params.sma_slow == 200 else "sma100"
    memory = {"cooldown_until": 0}

    def signal(history: pd.DataFrame, i: int, state: dict[str, Any]) -> dict[str, Any]:
        featured = history if "weekly_sma" in history.columns else add_uptrend_features(history)
        last = featured.iloc[-1]
        needed = [slow_col, "sma50", "weekly_close", "weekly_sma", "atr14"]
        if any(pd.isna(last.get(col)) for col in needed):
            return {"target_exposure": 0.0, "reason": "warmup"}
        close = float(last["close"])
        daily_ok = close > float(last[slow_col]) and float(last["sma50"]) > float(last[slow_col])
        weekly_ok = float(last["weekly_close"]) > float(last["weekly_sma"])
        in_position = float(state.get("quantity") or 0) > 0
        bars_held = int(state.get("bars_held") or 0)
        stop = _atr_stop(featured, state, params.atr_mult)
        exposure = _vol_scale(
            None if pd.isna(last.get("vol20")) else float(last["vol20"]),
            params.vol_target,
        )
        if (not in_position) and i < memory["cooldown_until"]:
            return {"target_exposure": 0.0, "reason": "cooldown", "score": 0.4}
        if daily_ok and weekly_ok:
            return {
                "target_exposure": exposure,
                "stop": stop,
                "reason": "mtf_regime_long",
                "score": 0.7,
            }
        if in_position and bars_held < params.min_hold_bars and close > float(last[slow_col]):
            return {
                "target_exposure": exposure,
                "stop": stop,
                "reason": "mtf_min_hold",
                "score": 0.55,
            }
        if in_position:
            memory["cooldown_until"] = i + params.cooldown_bars
        return {"target_exposure": 0.0, "reason": "mtf_stand_aside", "score": 0.35}

    return signal


@dataclass
class ChandelierParams:
    entry: int = 55
    atr_mult: float = 3.5
    sma_slow: int = 200
    cooldown_bars: int = 10
    vol_target: float | None = None


def make_chandelier_signal(params: ChandelierParams) -> SignalFn:
    high_col = "donchian55_high" if params.entry == 55 else "donchian40_high"
    memory = {"cooldown_until": 0}

    def signal(history: pd.DataFrame, i: int, state: dict[str, Any]) -> dict[str, Any]:
        featured = history if high_col in history.columns else add_uptrend_features(history)
        last = featured.iloc[-1]
        if pd.isna(last.get(high_col)) or pd.isna(last.get("sma200")) or pd.isna(last.get("atr14")):
            return {"target_exposure": 0.0, "reason": "warmup"}
        close = float(last["close"])
        in_position = float(state.get("quantity") or 0) > 0
        regime_ok = close > float(last["sma200"])
        stop = _atr_stop(featured, state, params.atr_mult)
        exposure = _vol_scale(
            None if pd.isna(last.get("vol20")) else float(last["vol20"]),
            params.vol_target,
        )
        if (not in_position) and i < memory["cooldown_until"]:
            return {"target_exposure": 0.0, "reason": "cooldown", "score": 0.4}
        if (not in_position) and regime_ok and close > float(last[high_col]):
            return {
                "target_exposure": exposure,
                "stop": stop,
                "reason": "chandelier_breakout",
                "score": 0.72,
            }
        if in_position and regime_ok:
            return {
                "target_exposure": exposure,
                "stop": stop,
                "reason": "chandelier_hold",
                "score": 0.6,
            }
        if in_position:
            memory["cooldown_until"] = i + params.cooldown_bars
        return {"target_exposure": 0.0, "reason": "chandelier_stand_aside", "score": 0.35}

    return signal


def make_ml_regime_gate(
    regime_signal: SignalFn,
    probabilities: pd.Series,
    threshold: float,
) -> SignalFn:
    """ML may only confirm a regime entry. It cannot open a trade by itself."""

    def signal(history: pd.DataFrame, i: int, state: dict[str, Any]) -> dict[str, Any]:
        decision = regime_signal(history, i, state)
        in_position = float(state.get("quantity") or 0) > 0
        ts = history.index[-1]
        prob = probabilities.loc[ts] if ts in probabilities.index else float("nan")
        if in_position:
            return decision
        if float(decision.get("target_exposure") or 0) <= 0:
            return decision
        if pd.isna(prob) or float(prob) < threshold:
            return {"target_exposure": 0.0, "reason": "ml_gate_reject", "score": 0.4}
        decision = dict(decision)
        decision["reason"] = "ml_gate_confirm"
        decision["score"] = float(prob)
        return decision

    return signal
