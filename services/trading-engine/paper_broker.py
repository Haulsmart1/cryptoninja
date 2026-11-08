from dataclasses import dataclass
import math
from datetime import datetime, timezone
from uuid import uuid4


@dataclass
class PaperTrade:
    id: str
    symbol: str
    side: str
    quantity: float
    price: float
    value_gbp: float
    status: str
    reason: str
    created_at: str


class PaperBroker:
    def __init__(self, starting_balance_gbp: float):
        self.cash_gbp = starting_balance_gbp
        self.trades: list[PaperTrade] = []

    def execute_trade(
        self,
        symbol: str,
        side: str,
        quantity: float,
        price: float,
        reason: str,
    ) -> PaperTrade:
        side = side.lower()
        if side not in {"buy", "sell"} or not all(math.isfinite(value) and value > 0 for value in (quantity, price)):
            raise ValueError("A valid side, quantity and price are required.")
        value_gbp = quantity * price
        if not math.isfinite(value_gbp) or (side == "buy" and value_gbp > self.cash_gbp):
            raise ValueError("Insufficient paper cash or invalid trade value.")

        trade = PaperTrade(
            id=str(uuid4()),
            symbol=symbol,
            side=side,
            quantity=quantity,
            price=price,
            value_gbp=value_gbp,
            status="filled",
            reason=reason,
            created_at=datetime.now(timezone.utc).isoformat(),
        )

        if side.lower() == "buy":
            self.cash_gbp -= value_gbp
        elif side.lower() == "sell":
            self.cash_gbp += value_gbp

        self.trades.append(trade)
        return trade
