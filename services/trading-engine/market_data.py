import math
import re

import requests


class MarketDataError(RuntimeError):
    pass


def valid_symbol(symbol: str) -> str:
    symbol = symbol.upper()
    if not re.fullmatch(r"[A-Z0-9]{2,12}-GBP", symbol):
        raise ValueError("Only GBP market symbols are supported.")
    return symbol


def get_price(symbol: str) -> float:
    symbol = valid_symbol(symbol)
    try:
        response = requests.get(f"https://api.exchange.coinbase.com/products/{symbol}/ticker", timeout=10)
        response.raise_for_status()
        price = float(response.json()["price"])
        if not math.isfinite(price) or price <= 0:
            raise ValueError("Invalid quote.")
        return price
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        raise MarketDataError(f"Market price unavailable for {symbol}.") from error


def get_btc_price() -> float:
    return get_price("BTC-GBP")
