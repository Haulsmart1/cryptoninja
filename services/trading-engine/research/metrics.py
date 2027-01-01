"""Performance metrics for honest after-fee equity curves."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def _safe_div(numerator: float, denominator: float) -> float:
    if denominator == 0 or not np.isfinite(denominator):
        return 0.0
    return float(numerator / denominator)


def max_drawdown(equity: pd.Series) -> float:
    if equity.empty:
        return 0.0
    peak = equity.cummax()
    drawdown = equity / peak - 1.0
    return float(drawdown.min()) if len(drawdown) else 0.0


def cagr(equity: pd.Series, periods_per_year: int = 365) -> float:
    if len(equity) < 2 or equity.iloc[0] <= 0:
        return 0.0
    years = (len(equity) - 1) / periods_per_year
    if years <= 0:
        return 0.0
    total = float(equity.iloc[-1] / equity.iloc[0])
    if total <= 0:
        return -1.0
    return float(total ** (1 / years) - 1)


def sharpe(returns: pd.Series, periods_per_year: int = 365) -> float:
    clean = returns.replace([np.inf, -np.inf], np.nan).dropna()
    if len(clean) < 2:
        return 0.0
    std = float(clean.std(ddof=1))
    if std == 0:
        return 0.0
    return float(clean.mean() / std * np.sqrt(periods_per_year))


def sortino(returns: pd.Series, periods_per_year: int = 365) -> float:
    clean = returns.replace([np.inf, -np.inf], np.nan).dropna()
    if len(clean) < 2:
        return 0.0
    downside = clean[clean < 0]
    if downside.empty:
        return float("inf") if clean.mean() > 0 else 0.0
    std = float(downside.std(ddof=1))
    if std == 0:
        return 0.0
    return float(clean.mean() / std * np.sqrt(periods_per_year))


def summarise_backtest(result: dict[str, Any], periods_per_year: int = 365) -> dict[str, Any]:
    equity = result["equity"]
    returns = equity.pct_change().fillna(0.0)
    trades = result.get("trades", [])
    wins = [trade for trade in trades if trade.get("pnl", 0) > 0]
    closed = [trade for trade in trades if trade.get("side") == "sell"]
    entries = [trade for trade in trades if trade.get("side") == "buy"]
    exposure = result.get("exposure")
    if exposure is None:
        exposure_pct = 0.0
    else:
        exposure_pct = float(pd.Series(exposure).mean()) if len(exposure) else 0.0

    sortino_value = sortino(returns, periods_per_year)
    return {
        "cagr": cagr(equity, periods_per_year),
        "max_drawdown": max_drawdown(equity),
        "sharpe": sharpe(returns, periods_per_year),
        "sortino": None if not np.isfinite(sortino_value) else sortino_value,
        "trades": len(closed) if closed else len(entries),
        "fees_paid": float(result.get("fees_paid", 0.0)),
        "win_rate": _safe_div(len(wins), len(closed)),
        "exposure": exposure_pct,
        "final_equity": float(equity.iloc[-1]) if len(equity) else 0.0,
        "total_return": float(equity.iloc[-1] / equity.iloc[0] - 1) if len(equity) else 0.0,
        "start_equity": float(equity.iloc[0]) if len(equity) else 0.0,
    }
