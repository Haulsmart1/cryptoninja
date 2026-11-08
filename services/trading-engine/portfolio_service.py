from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
import math
from typing import Any

import httpx


class PortfolioDataError(RuntimeError):
    """Stored ledger cannot safely be used to value an account."""


class PriceUnavailable(RuntimeError):
    """A held asset has no valid market quote. Never value it at zero or cost."""


@dataclass
class Position:
    symbol: str
    quantity: float = 0.0
    cost_basis_gbp: float = 0.0

    @property
    def average_entry(self) -> float:
        return self.cost_basis_gbp / self.quantity if self.quantity > 0 else 0.0


def trade_time(trade: dict) -> datetime:
    try:
        value = datetime.fromisoformat(str(trade["created_at"]).replace("Z", "+00:00"))
        if value.tzinfo is None:
            raise ValueError("Timestamp requires a timezone.")
        return value.astimezone(timezone.utc)
    except (KeyError, TypeError, ValueError) as error:
        raise PortfolioDataError("A filled trade has an invalid timestamp.") from error


class PortfolioService:
    def __init__(self, starting_balance_gbp: float, trade_loader: Callable[[], list[dict[str, Any]]], price_provider: Callable[[str], float]) -> None:
        if not math.isfinite(starting_balance_gbp) or starting_balance_gbp <= 0:
            raise ValueError("Starting balance must be greater than zero and finite.")
        self.starting_balance_gbp = float(starting_balance_gbp)
        self.trade_loader = trade_loader
        self.price_provider = price_provider

    def get_summary(self) -> dict[str, Any]:
        # Unfilled, cancelled and rejected orders never affect balances.
        trades = [trade for trade in self.trade_loader() if str(trade.get("status", "filled")).lower() in {"filled", "filled_paper"}]
        trades.sort(key=lambda trade: (trade_time(trade), str(trade.get("id", ""))))
        cash = self.starting_balance_gbp
        positions: dict[str, Position] = {}
        realised_pnl = 0.0
        daily_pnl = 0.0
        today = datetime.now(timezone.utc).date()
        filled_count = 0
        for trade in trades:
            symbol = str(trade.get("symbol", "")).upper()
            side = str(trade.get("side", "")).lower()
            quantity = self._number(trade.get("quantity"))
            price = self._number(trade.get("price"))
            if not symbol or side not in {"buy", "sell"} or quantity <= 0 or price <= 0:
                if "status" in trade:
                    raise PortfolioDataError("A filled trade has an invalid symbol, side, quantity or price.")
                # Compatibility with old, unfilled demo rows without a status.
                continue
            position = positions.setdefault(symbol, Position(symbol))
            value = quantity * price
            if not math.isfinite(value):
                raise PortfolioDataError("A filled trade has an invalid value.")
            if side == "buy":
                if value > cash + 0.000001:
                    raise PortfolioDataError("Paper ledger spends more cash than available.")
                cash -= value
                position.quantity += quantity
                position.cost_basis_gbp += value
            else:
                if quantity > position.quantity + 0.000000001:
                    raise PortfolioDataError("Paper ledger sells more quantity than held.")
                removed_cost = quantity * position.average_entry
                profit = value - removed_cost
                cash += value
                position.quantity = max(0.0, position.quantity - quantity)
                position.cost_basis_gbp = max(0.0, position.cost_basis_gbp - removed_cost)
                realised_pnl += profit
                if trade_time(trade).date() == today:
                    daily_pnl += profit
                if position.quantity < 0.000000001:
                    position.quantity = position.cost_basis_gbp = 0.0
            filled_count += 1

        # A single quote per symbol keeps all totals and position rows consistent.
        quotes: dict[str, float] = {}
        open_positions = []
        holdings_value = cost_basis = unrealised_pnl = 0.0
        for position in positions.values():
            if position.quantity <= 0:
                continue
            live_price = self._price(position.symbol)
            quotes[position.symbol] = live_price
            value = position.quantity * live_price
            pnl = value - position.cost_basis_gbp
            holdings_value += value
            cost_basis += position.cost_basis_gbp
            unrealised_pnl += pnl
            open_positions.append({
                "symbol": position.symbol, "quantity": round(position.quantity, 8),
                "average_entry": round(position.average_entry, 2), "live_price": live_price,
                "cost_basis_gbp": round(position.cost_basis_gbp, 2), "market_value_gbp": round(value, 2),
                "unrealised_pnl_gbp": round(pnl, 2),
                "return_percent": round(pnl / position.cost_basis_gbp * 100, 4) if position.cost_basis_gbp else 0.0,
            })
        # Cash-only portfolios can still be valued during a market-data outage.
        btc_price = quotes.get("BTC-GBP")
        if btc_price is None:
            try:
                btc_price = self._price("BTC-GBP")
            except PriceUnavailable:
                btc_price = None
        value = cash + holdings_value
        pnl = value - self.starting_balance_gbp
        return {
            "starting_balance_gbp": self.starting_balance_gbp,
            "as_of": datetime.now(timezone.utc).isoformat(),
            # Execution must use ledger precision, never rounded display cash.
            "available_cash_gbp": max(0.0, cash),
            "cash": round(cash, 2), "invested": round(cost_basis, 2), "market_value": round(holdings_value, 2),
            "portfolio_value": round(value, 2), "realised_pnl": round(realised_pnl, 2),
            "daily_realised_pnl": round(daily_pnl, 2),
            "unrealised_pnl": round(unrealised_pnl, 2), "unrealized_pnl": round(unrealised_pnl, 2),
            "total_pnl": round(pnl, 2), "return_percent": round(pnl / self.starting_balance_gbp * 100, 4),
            "open_positions": open_positions, "open_position_count": len(open_positions),
            "trade_count": filled_count, "btc_price": btc_price,
        }

    def _price(self, symbol: str) -> float:
        try:
            price = float(self.price_provider(symbol))
            if not math.isfinite(price) or price <= 0:
                raise ValueError("Invalid quote.")
            return price
        except Exception as error:
            raise PriceUnavailable(f"Live price unavailable for {symbol}.") from error

    @staticmethod
    def _number(value: Any) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return 0.0
        if not math.isfinite(number):
            raise PortfolioDataError("A filled trade contains a non-finite number.")
        return number


class SupabaseTradeLoader:
    """Every read is scoped by owner AND uses the user's JWT so RLS applies."""
    def __init__(self, supabase_url: str, api_key: str, user_id: str, access_token: str) -> None:
        if not all((supabase_url, api_key, user_id, access_token)):
            raise PortfolioDataError("Authenticated Supabase portfolio access is required.")
        self.supabase_url = supabase_url.rstrip("/")
        self.api_key, self.user_id, self.access_token = api_key, user_id, access_token

    def __call__(self) -> list[dict[str, Any]]:
        trades: list[dict[str, Any]] = []
        with httpx.Client(timeout=10) as client:
            while True:
                response = client.get(f"{self.supabase_url}/rest/v1/paper_trade_logs", headers={
                    "apikey": self.api_key, "Authorization": f"Bearer {self.access_token}",
                }, params={
                    "select": "id,symbol,side,quantity,price,value_gbp,status,cash_gbp,created_at,user_id",
                    "user_id": f"eq.{self.user_id}", "order": "created_at.asc,id.asc",
                    "limit": 500, "offset": len(trades),
                })
                response.raise_for_status()
                try:
                    page = response.json()
                except ValueError as error:
                    raise PortfolioDataError("Supabase returned an invalid trade ledger.") from error
                if not isinstance(page, list) or any(not isinstance(row, dict) or row.get("user_id") != self.user_id for row in page):
                    raise PortfolioDataError("Supabase returned an invalid or mismatched trade ledger.")
                if not page:
                    return trades
                seen = {row["id"] for row in trades}
                page_ids = [row.get("id") for row in page]
                if len(set(page_ids)) != len(page_ids) or any(row_id in seen or not row_id for row_id in page_ids):
                    raise PortfolioDataError("Supabase returned a duplicate or incomplete trade ledger.")
                # Read until empty: even a server max_rows below 500 must not truncate balances.
                trades.extend(page)
