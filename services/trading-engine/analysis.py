import math

import requests

from market_data import MarketDataError, valid_symbol


def analyze_market(symbol: str) -> dict:
    symbol = valid_symbol(symbol)
    try:
        response = requests.get(f"https://api.exchange.coinbase.com/products/{symbol}/candles", params={"granularity": 3600}, timeout=10)
        response.raise_for_status()
        candles = response.json()
        if not isinstance(candles, list) or len(candles) < 20:
            raise ValueError("At least 20 hourly candles are required.")
        closes = [float(row[4]) for row in sorted(candles, key=lambda row: float(row[0]))[-20:]]
        if any(not math.isfinite(value) or value <= 0 for value in closes):
            raise ValueError("Candles contain invalid prices.")
        price = closes[-1]
        sma20 = sum(closes) / 20
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as error:
        raise MarketDataError(f"Market analysis unavailable for {symbol}.") from error
    trend = "Bullish" if price > sma20 else "Bearish" if price < sma20 else "Neutral"
    return {
        "symbol": symbol, "action": "BUY" if trend == "Bullish" else "SELL" if trend == "Bearish" else "HOLD",
        "confidence": 88 if trend == "Bullish" else 54,
        "trend": trend, "momentum": "Strong" if abs(price - sma20) / sma20 > 0.02 else "Moderate",
        "price": round(price, 2), "sma20": round(sma20, 2),
        "reason": f"Price {'above' if trend == 'Bullish' else 'below' if trend == 'Bearish' else 'at'} SMA20.",
    }
