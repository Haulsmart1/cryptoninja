"""Durable paper-ledger reconstruction."""

from __future__ import annotations

from typing import Any

from paper_broker import PaperBroker


class LedgerWriteError(RuntimeError):
    """Raised when a paper fill cannot be saved."""


def restore_broker(
    trades: list[dict[str, Any]],
    starting_balance_gbp: float,
    max_trade_size_gbp: float,
) -> PaperBroker:
    broker = PaperBroker(
        starting_balance_gbp=starting_balance_gbp,
        max_trade_size_gbp=max_trade_size_gbp,
    )

    ordered = sorted(
        trades,
        key=lambda trade: str(trade.get("created_at", "")),
    )

    for row in ordered:
        status = str(row.get("status", "")).strip().lower()
        if status and status != "filled_paper":
            continue

        broker.apply_saved_fill(
            trade_id=str(row.get("engine_trade_id") or row.get("id") or ""),
            symbol=str(row.get("symbol", "")),
            side=str(row.get("side", "")),
            quantity=float(row.get("quantity") or 0),
            price=float(row.get("price") or 0),
            reason=str(row.get("reason") or "Saved paper fill."),
            created_at=str(row.get("created_at") or ""),
        )

    return broker
