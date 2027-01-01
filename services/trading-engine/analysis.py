"""Market analysis backed by the chosen strategy, not a hard-coded SMA flag."""

from __future__ import annotations

from strategies.runtime import evaluate_symbol


def analyze_market(symbol: str, position_qty: float = 0.0, peak_price: float = 0.0):
    try:
        decision = evaluate_symbol(
            symbol.upper(),
            position_qty=position_qty,
            peak_price=peak_price,
        )
        return decision.to_analysis_dict()
    except Exception as ex:
        return {
            "symbol": symbol,
            "action": "HOLD",
            "confidence": 50,
            "trend": "Unknown",
            "momentum": "Unknown",
            "rsi": 50.0,
            "reason": str(ex) or "Analysis unavailable.",
        }
