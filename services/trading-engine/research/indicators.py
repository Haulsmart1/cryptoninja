"""Causal technical indicators. Every value at t uses only data through t."""

from __future__ import annotations

import numpy as np
import pandas as pd


def sma(series: pd.Series, window: int) -> pd.Series:
    return series.rolling(window, min_periods=window).mean()


def ema(series: pd.Series, window: int) -> pd.Series:
    return series.ewm(span=window, adjust=False, min_periods=window).mean()


def true_range(frame: pd.DataFrame) -> pd.Series:
    prev_close = frame["close"].shift(1)
    high_low = frame["high"] - frame["low"]
    high_close = (frame["high"] - prev_close).abs()
    low_close = (frame["low"] - prev_close).abs()
    return pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)


def atr(frame: pd.DataFrame, window: int = 14) -> pd.Series:
    return true_range(frame).rolling(window, min_periods=window).mean()


def rsi(series: pd.Series, window: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1 / window, min_periods=window, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / window, min_periods=window, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    out = 100 - (100 / (1 + rs))
    return out.fillna(50.0)


def realized_vol(series: pd.Series, window: int = 20, periods_per_year: int = 365) -> pd.Series:
    returns = np.log(series).diff()
    return returns.rolling(window, min_periods=window).std() * np.sqrt(periods_per_year)


def donchian_high(series: pd.Series, window: int) -> pd.Series:
    # Prior window only: today's close is compared with yesterday's channel.
    return series.shift(1).rolling(window, min_periods=window).max()


def donchian_low(series: pd.Series, window: int) -> pd.Series:
    return series.shift(1).rolling(window, min_periods=window).min()


def zscore(series: pd.Series, window: int) -> pd.Series:
    mean = series.rolling(window, min_periods=window).mean()
    std = series.rolling(window, min_periods=window).std()
    return (series - mean) / std.replace(0.0, np.nan)


def add_research_features(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    close = out["close"]
    out["sma20"] = sma(close, 20)
    out["sma50"] = sma(close, 50)
    out["sma100"] = sma(close, 100)
    out["sma200"] = sma(close, 200)
    out["atr14"] = atr(out, 14)
    out["rsi14"] = rsi(close, 14)
    out["vol20"] = realized_vol(close, 20)
    out["vol60"] = realized_vol(close, 60)
    out["ret1"] = close.pct_change(1)
    out["ret5"] = close.pct_change(5)
    out["ret20"] = close.pct_change(20)
    out["ret60"] = close.pct_change(60)
    out["ret120"] = close.pct_change(120)
    out["dist_sma50"] = close / out["sma50"] - 1.0
    out["dist_sma200"] = close / out["sma200"] - 1.0
    out["atr_pct"] = out["atr14"] / close
    out["volume_z20"] = zscore(out["volume"], 20)
    out["donchian20_high"] = donchian_high(close, 20)
    out["donchian55_high"] = donchian_high(close, 55)
    out["donchian10_low"] = donchian_low(close, 10)
    out["donchian20_low"] = donchian_low(close, 20)
    return out
