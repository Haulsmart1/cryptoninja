"""Walk-forward and held-out evaluation helpers."""

from __future__ import annotations

from typing import Any, Callable

import pandas as pd

from research.backtest import BacktestConfig, run_backtest
from research.metrics import summarise_backtest

SignalFactory = Callable[[pd.DataFrame], Callable]


def slice_frame(frame: pd.DataFrame, start: str | None, end: str | None) -> pd.DataFrame:
    out = frame
    if start:
        out = out.loc[out.index >= pd.Timestamp(start, tz="UTC")]
    if end:
        out = out.loc[out.index < pd.Timestamp(end, tz="UTC")]
    return out


def evaluate_signal(
    frame: pd.DataFrame,
    signal_fn,
    config: BacktestConfig | None = None,
    warmup: int = 200,
    trade_start=None,
) -> dict[str, Any]:
    result = run_backtest(
        frame,
        signal_fn,
        config=config,
        warmup=warmup,
        trade_start=trade_start,
    )
    summary = summarise_backtest(result)
    summary["equity"] = result["equity"]
    summary["exposure_series"] = result["exposure"]
    summary["trade_log"] = result["trades"]
    return summary


def tune_on_train(
    train: pd.DataFrame,
    candidates: list[tuple[str, Any, Callable]],
    config: BacktestConfig | None = None,
) -> tuple[str, Any, dict[str, Any]]:
    best_name = ""
    best_params = None
    best_summary: dict[str, Any] | None = None
    best_score = -1e18
    for name, params, factory in candidates:
        summary = evaluate_signal(train, factory(params), config=config)
        score = float(summary["sharpe"]) - 0.15 * abs(float(summary["max_drawdown"]))
        if score > best_score:
            best_score = score
            best_name = name
            best_params = params
            best_summary = summary
    if best_summary is None:
        raise ValueError("No candidates to tune.")
    return best_name, best_params, best_summary


def format_metric_row(name: str, summary: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": name,
        "cagr": round(float(summary["cagr"]), 4),
        "max_drawdown": round(float(summary["max_drawdown"]), 4),
        "sharpe": round(float(summary["sharpe"]), 3),
        "sortino": None if summary["sortino"] is None else round(float(summary["sortino"]), 3),
        "trades": int(summary["trades"]),
        "fees_paid": round(float(summary["fees_paid"]), 2),
        "win_rate": round(float(summary["win_rate"]), 3),
        "exposure": round(float(summary["exposure"]), 3),
        "total_return": round(float(summary["total_return"]), 4),
        "final_equity": round(float(summary["final_equity"]), 2),
    }
