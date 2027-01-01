"""Runtime strategy evaluation for paper (and later owner-only live) cycles.

Training never happens here. The engine loads a small JSON parameter/model file
and scores the latest public candles.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

import pandas as pd

from marketdata.candles import candles_to_frame, default_http_get, EXCHANGE_CANDLES_URL
from research.indicators import add_research_features, rsi
from research.ml import LogisticModel, probability_series
from research.strategies import (
    TrendParams,
    make_blend_signal,
    make_division_signal,
    make_gated_signal,
    make_ml_signal,
    make_trend_signal,
)

ENGINE_DIR = Path(__file__).resolve().parents[1]
CHOSEN_PATH = ENGINE_DIR / "models" / "chosen_strategy.json"
DEFAULT_PRODUCTS = ("BTC-GBP", "ETH-GBP", "SOL-GBP")


@dataclass
class StrategyDecision:
    symbol: str
    action: str
    confidence: float
    trend: str
    momentum: str
    price: float
    sma20: float
    sma50: float
    sma200: float
    rsi: float
    reason: str
    target_exposure: float
    stop: float | None
    score: float
    strategy_id: str
    atr: float | None = None

    def to_analysis_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["sma20"] = round(self.sma20, 2) if self.sma20 else 0.0
        payload["price"] = round(self.price, 2)
        payload["confidence"] = round(self.confidence, 2)
        payload["rsi"] = round(self.rsi, 2)
        return payload


def load_chosen_strategy() -> dict[str, Any]:
    if CHOSEN_PATH.exists():
        return json.loads(CHOSEN_PATH.read_text())
    return {
        "strategy_id": "trend_50_200_3.5",
        "product": "BTC-GBP",
        "decision_timeframe": "1d",
        "trend_params": {"sma_fast": 50, "sma_slow": 200, "atr_mult": 3.5, "vol_cap": 1.2},
        "ml_model": None,
        "blend_weight_ml": 0.3,
        "fee_rate": 0.012,
        "min_confidence": 55,
    }


def fetch_daily_candles(symbol: str, http_get=None) -> pd.DataFrame:
    getter = http_get or default_http_get
    url = EXCHANGE_CANDLES_URL.format(product_id=symbol.upper())
    rows = getter(url, {"granularity": 86400})
    frame = candles_to_frame(rows)
    if frame.empty:
        raise RuntimeError(f"No daily candles returned for {symbol}.")
    return frame


def _trend_label(price: float, sma200: float) -> str:
    if sma200 <= 0:
        return "Unknown"
    return "Bullish" if price > sma200 else "Bearish"


def _momentum_label(price: float, sma50: float) -> str:
    if sma50 <= 0:
        return "Unknown"
    gap = abs(price - sma50) / sma50
    if gap > 0.03:
        return "Strong"
    if gap > 0.01:
        return "Moderate"
    return "Weak"


def evaluate_frame(
    frame: pd.DataFrame,
    symbol: str,
    position_qty: float = 0.0,
    peak_price: float = 0.0,
    chosen: dict[str, Any] | None = None,
) -> StrategyDecision:
    cfg = chosen or load_chosen_strategy()
    featured = add_research_features(frame)
    last = featured.iloc[-1]
    price = float(last["close"])
    sma20 = float(last["sma20"]) if pd.notna(last.get("sma20")) else 0.0
    sma50 = float(last["sma50"]) if pd.notna(last.get("sma50")) else 0.0
    sma200 = float(last["sma200"]) if pd.notna(last.get("sma200")) else 0.0
    rsi_value = float(last["rsi14"]) if pd.notna(last.get("rsi14")) else float(rsi(featured["close"]).iloc[-1])
    atr_value = float(last["atr14"]) if pd.notna(last.get("atr14")) else None

    trend_params = TrendParams(**{
        key: cfg.get("trend_params", {}).get(key, getattr(TrendParams(), key))
        for key in ("sma_fast", "sma_slow", "atr_mult", "vol_cap")
    })
    trend_fn = make_trend_signal(trend_params)
    state = {
        "quantity": position_qty,
        "peak_price": peak_price or price,
    }
    strategy_id = str(cfg.get("strategy_id") or "trend")
    model_payload = cfg.get("ml_model")
    decision: dict[str, Any]

    if strategy_id == "cash":
        decision = {
            "target_exposure": 0.0,
            "reason": "Stand aside: no active model beat cash or buy-and-hold after fees out of sample.",
            "score": 0.50,
        }
    elif strategy_id.startswith("combo_") or strategy_id.startswith("ml_"):
        if not model_payload:
            decision = trend_fn(featured, len(featured) - 1, state)
            strategy_id = "trend_fallback"
        else:
            model = LogisticModel.from_dict(model_payload)
            probs = probability_series(frame, model)
            ml_fn = make_ml_signal(probs, threshold=0.58)
            if strategy_id == "combo_gate":
                decision = make_gated_signal(ml_fn, trend_fn)(featured, len(featured) - 1, state)
            elif strategy_id == "combo_blend":
                decision = make_blend_signal(
                    probs,
                    trend_fn,
                    ml_weight=float(cfg.get("blend_weight_ml") or 0.3),
                )(featured, len(featured) - 1, state)
            elif strategy_id == "combo_division":
                decision = make_division_signal(
                    probs,
                    threshold=0.58,
                    atr_mult=trend_params.atr_mult,
                )(featured, len(featured) - 1, state)
            else:
                decision = ml_fn(featured, len(featured) - 1, state)
    else:
        decision = trend_fn(featured, len(featured) - 1, state)

    target = float(decision.get("target_exposure") or 0.0)
    score = float(decision.get("score") or 0.0)
    confidence = max(0.0, min(100.0, score * 100.0))
    if position_qty > 0 and target <= 0:
        action = "SELL"
    elif position_qty <= 0 and target > 0:
        action = "BUY"
    else:
        action = "HOLD"

    stop = decision.get("stop")
    return StrategyDecision(
        symbol=symbol.upper(),
        action=action,
        confidence=confidence,
        trend=_trend_label(price, sma200),
        momentum=_momentum_label(price, sma50),
        price=price,
        sma20=sma20,
        sma50=sma50,
        sma200=sma200,
        rsi=rsi_value,
        reason=str(decision.get("reason") or "No signal."),
        target_exposure=target,
        stop=None if stop is None else float(stop),
        score=score,
        strategy_id=strategy_id,
        atr=atr_value,
    )


def evaluate_symbol(
    symbol: str,
    position_qty: float = 0.0,
    peak_price: float = 0.0,
    frame: pd.DataFrame | None = None,
    http_get=None,
) -> StrategyDecision:
    candles = frame if frame is not None else fetch_daily_candles(symbol, http_get=http_get)
    return evaluate_frame(
        candles,
        symbol=symbol,
        position_qty=position_qty,
        peak_price=peak_price,
    )
