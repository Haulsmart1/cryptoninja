"""Event-driven, next-bar, long-only spot backtester.

Signals are computed on bar t close and filled at bar t+1 open. Protective
stops are checked on the execution bar's range. Fees, slippage, and a minimum
order size hit a cash and position ledger. The signal never sees a future bar.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np
import pandas as pd

SignalFn = Callable[[pd.DataFrame, int, dict[str, Any]], dict[str, Any]]


@dataclass
class BacktestConfig:
    starting_cash: float = 10_000.0
    fee_rate: float = 0.012
    slippage_rate: float = 0.0005
    min_order_gbp: float = 0.72
    max_position_frac: float = 1.0
    execution: str = "taker"
    maker_wait_bars: int = 2
    stop_fee_rate: float | None = None


@dataclass
class Ledger:
    cash: float
    quantity: float = 0.0
    avg_entry: float = 0.0
    fees_paid: float = 0.0
    trades: list[dict[str, Any]] = field(default_factory=list)

    def equity(self, price: float) -> float:
        return self.cash + self.quantity * price


def _clip_qty(quantity: float) -> float:
    return float(np.floor(max(quantity, 0.0) * 1e8) / 1e8)


def run_backtest(
    frame: pd.DataFrame,
    signal_fn: SignalFn,
    config: BacktestConfig | None = None,
    warmup: int = 200,
    trade_start=None,
) -> dict[str, Any]:
    cfg = config or BacktestConfig()
    if frame.empty:
        raise ValueError("Cannot backtest an empty frame.")

    data = frame.copy().sort_index()
    ledger = Ledger(cash=float(cfg.starting_cash))
    equity = pd.Series(index=data.index, dtype=float)
    exposure = pd.Series(index=data.index, dtype=float)
    state: dict[str, Any] = {"peak_price": 0.0, "stop": None, "bars_held": 0}
    pending: dict[str, Any] | None = None
    stop_fee = cfg.fee_rate if cfg.stop_fee_rate is None else cfg.stop_fee_rate

    equity.iloc[0] = ledger.equity(float(data["close"].iloc[0]))
    exposure.iloc[0] = 0.0

    for i in range(len(data) - 1):
        close_i = float(data["close"].iloc[i])
        next_row = data.iloc[i + 1]
        next_open = float(next_row["open"])
        next_high = float(next_row["high"])
        next_low = float(next_row["low"])
        next_close = float(next_row["close"])
        ts_next = data.index[i + 1]

        trade_start_ts = None
        if trade_start is not None:
            trade_start_ts = pd.Timestamp(trade_start)
            if trade_start_ts.tzinfo is None:
                trade_start_ts = trade_start_ts.tz_localize("UTC")
        before_trade_start = trade_start_ts is not None and data.index[i] < trade_start_ts
        if i < warmup or before_trade_start:
            equity.iloc[i + 1] = ledger.equity(next_close)
            exposure.iloc[i + 1] = 1.0 if ledger.quantity > 0 else 0.0
            continue

        history = data.iloc[: i + 1]
        decision = signal_fn(
            history,
            i,
            {
                "quantity": ledger.quantity,
                "cash": ledger.cash,
                "avg_entry": ledger.avg_entry,
                "equity": ledger.equity(close_i),
                "stop": state.get("stop"),
                "peak_price": state.get("peak_price"),
                "bars_held": state.get("bars_held"),
            },
        )

        target = max(0.0, min(float(decision.get("target_exposure", 0.0)), cfg.max_position_frac))
        reason = str(decision.get("reason", ""))
        proposed_stop = decision.get("stop")

        stopped_this_bar = False
        if ledger.quantity > 0 and state.get("stop") is not None:
            stop_price = float(state["stop"])
            if next_open <= stop_price or next_low <= stop_price:
                fill = min(next_open, stop_price) * (1 - cfg.slippage_rate)
                _sell(ledger, fill, cfg, ts_next, "stop", fee_rate=stop_fee)
                state = {"peak_price": 0.0, "stop": None, "bars_held": 0}
                pending = None
                stopped_this_bar = True

        if cfg.execution == "maker" and not stopped_this_bar:
            pending, filled = _try_maker_fill(
                pending,
                ledger,
                cfg,
                ts_next,
                next_open,
                next_high,
                next_low,
                close_i,
                target,
                reason,
            )
            if filled and ledger.quantity > 0 and proposed_stop is not None:
                state["peak_price"] = max(float(state.get("peak_price") or next_open), next_high)
                state["stop"] = float(proposed_stop)
            if filled and ledger.quantity <= 0:
                state = {"peak_price": 0.0, "stop": None, "bars_held": 0}
            if ledger.quantity > 0:
                state["bars_held"] = int(state.get("bars_held") or 0) + 1
                state["peak_price"] = max(float(state.get("peak_price") or next_high), next_high)
                if proposed_stop is not None:
                    trail = float(proposed_stop)
                    prev = state.get("stop")
                    state["stop"] = trail if prev is None else max(float(prev), trail)
                if state.get("stop") is not None and next_low <= float(state["stop"]):
                    fill = min(next_open, float(state["stop"])) * (1 - cfg.slippage_rate)
                    _sell(ledger, fill, cfg, ts_next, "stop", fee_rate=stop_fee)
                    state = {"peak_price": 0.0, "stop": None, "bars_held": 0}
                    pending = None
            equity.iloc[i + 1] = ledger.equity(next_close)
            exposure.iloc[i + 1] = 1.0 if ledger.quantity > 0 else 0.0
            continue

        equity_now = ledger.equity(next_open)
        desired_value = target * equity_now
        current_value = ledger.quantity * next_open

        if stopped_this_bar:
            pass
        elif ledger.quantity > 0 and target <= 0:
            fill = next_open * (1 - cfg.slippage_rate)
            _sell(ledger, fill, cfg, ts_next, reason or "exit")
            state = {"peak_price": 0.0, "stop": None, "bars_held": 0}
        elif target > 0 and desired_value - current_value >= cfg.min_order_gbp:
            spend = min(ledger.cash / (1 + cfg.fee_rate), desired_value - current_value)
            if spend >= cfg.min_order_gbp:
                fill = next_open * (1 + cfg.slippage_rate)
                _buy(ledger, spend, fill, cfg, ts_next, reason or "enter")
                state["peak_price"] = max(float(state.get("peak_price") or fill), fill)
                if proposed_stop is not None:
                    state["stop"] = float(proposed_stop)
        elif target > 0 and current_value - desired_value >= cfg.min_order_gbp and next_open > 0:
            qty = min(ledger.quantity, (current_value - desired_value) / next_open)
            fill = next_open * (1 - cfg.slippage_rate)
            _sell(ledger, fill, cfg, ts_next, reason or "reduce", quantity=qty)

        if ledger.quantity > 0:
            state["bars_held"] = int(state.get("bars_held") or 0) + 1
            state["peak_price"] = max(float(state.get("peak_price") or next_high), next_high)
            if proposed_stop is not None:
                trail = float(proposed_stop)
                prev = state.get("stop")
                state["stop"] = trail if prev is None else max(float(prev), trail)
            # A new entry filled at the open may still stop later in the same bar.
            if state.get("stop") is not None and next_low <= float(state["stop"]):
                fill = min(next_open, float(state["stop"])) * (1 - cfg.slippage_rate)
                _sell(ledger, fill, cfg, ts_next, "stop", fee_rate=stop_fee)
                state = {"peak_price": 0.0, "stop": None, "bars_held": 0}

        equity.iloc[i + 1] = ledger.equity(next_close)
        exposure.iloc[i + 1] = 1.0 if ledger.quantity > 0 else 0.0

    return {
        "equity": equity.ffill(),
        "exposure": exposure.fillna(0.0),
        "trades": ledger.trades,
        "fees_paid": ledger.fees_paid,
        "cash": ledger.cash,
        "quantity": ledger.quantity,
        "config": cfg,
    }


def _buy(
    ledger: Ledger,
    spend_gbp: float,
    fill_price: float,
    cfg: BacktestConfig,
    timestamp,
    reason: str,
) -> None:
    if fill_price <= 0 or spend_gbp < cfg.min_order_gbp:
        return
    quantity = _clip_qty(spend_gbp / fill_price)
    if quantity <= 0:
        return
    cost = quantity * fill_price
    fee = cost * cfg.fee_rate
    if cost + fee > ledger.cash + 1e-9:
        return
    new_qty = ledger.quantity + quantity
    ledger.avg_entry = (
        (ledger.avg_entry * ledger.quantity + cost) / new_qty if new_qty else 0.0
    )
    ledger.quantity = new_qty
    ledger.cash -= cost + fee
    ledger.fees_paid += fee
    ledger.trades.append(
        {
            "time": str(timestamp),
            "side": "buy",
            "quantity": quantity,
            "price": fill_price,
            "value": cost,
            "fee": fee,
            "reason": reason,
            "pnl": 0.0,
        }
    )


def _try_maker_fill(
    pending: dict[str, Any] | None,
    ledger: Ledger,
    cfg: BacktestConfig,
    timestamp,
    next_open: float,
    next_high: float,
    next_low: float,
    signal_close: float,
    target: float,
    reason: str,
) -> tuple[dict[str, Any] | None, bool]:
    """Post-only model: reject if the next open would take, fill only if price trades through."""
    wanted_long = target > 0
    if pending is None:
        if wanted_long and ledger.quantity <= 0:
            pending = {"side": "buy", "limit": signal_close, "bars_left": cfg.maker_wait_bars, "reason": reason}
        elif (not wanted_long) and ledger.quantity > 0:
            pending = {"side": "sell", "limit": signal_close, "bars_left": cfg.maker_wait_bars, "reason": reason}
        else:
            return None, False

    side = pending["side"]
    limit = float(pending["limit"])
    filled = False
    if side == "buy":
        # Post-only buy is rejected if it would immediately take the offer.
        if next_open <= limit:
            pending["bars_left"] -= 1
        elif next_low <= limit:
            spend = min(ledger.cash / (1 + cfg.fee_rate), max(target, 0.0) * ledger.equity(limit))
            if spend >= cfg.min_order_gbp:
                _buy(ledger, spend, limit, cfg, timestamp, pending.get("reason") or "maker_enter")
                filled = ledger.quantity > 0
            pending = None
        else:
            pending["bars_left"] -= 1
    else:
        if next_open >= limit:
            pending["bars_left"] -= 1
        elif next_high >= limit:
            _sell(ledger, limit, cfg, timestamp, pending.get("reason") or "maker_exit")
            filled = True
            pending = None
        else:
            pending["bars_left"] -= 1

    if pending is not None and pending["bars_left"] <= 0:
        pending = None
    if pending is not None and ((side == "buy" and not wanted_long) or (side == "sell" and wanted_long)):
        pending = None
    return pending, filled


def _sell(
    ledger: Ledger,
    fill_price: float,
    cfg: BacktestConfig,
    timestamp,
    reason: str,
    quantity: float | None = None,
    fee_rate: float | None = None,
) -> None:
    qty = ledger.quantity if quantity is None else min(ledger.quantity, quantity)
    qty = _clip_qty(qty)
    if qty <= 0 or fill_price <= 0:
        return
    value = qty * fill_price
    if value < cfg.min_order_gbp and qty + 1e-12 < ledger.quantity:
        return
    rate = cfg.fee_rate if fee_rate is None else fee_rate
    fee = value * rate
    pnl = (fill_price - ledger.avg_entry) * qty - fee
    ledger.cash += value - fee
    ledger.fees_paid += fee
    ledger.quantity -= qty
    if ledger.quantity <= 1e-8 or ledger.quantity * fill_price < 0.01:
        ledger.quantity = 0.0
        ledger.avg_entry = 0.0
    ledger.trades.append(
        {
            "time": str(timestamp),
            "side": "sell",
            "quantity": qty,
            "price": fill_price,
            "value": value,
            "fee": fee,
            "reason": reason,
            "pnl": pnl,
        }
    )


def buy_and_hold_signal(history: pd.DataFrame, i: int, state: dict[str, Any]) -> dict[str, Any]:
    return {"target_exposure": 1.0, "reason": "buy_and_hold"}


def cash_signal(history: pd.DataFrame, i: int, state: dict[str, Any]) -> dict[str, Any]:
    return {"target_exposure": 0.0, "reason": "cash"}
