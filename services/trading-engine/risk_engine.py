from dataclasses import dataclass

from engine_state import STATE, EngineStateStore


@dataclass
class RiskDecision:
    allowed: bool
    reason: str


class RiskEngine:
    def __init__(
        self,
        max_trade_size_gbp: float,
        max_daily_loss_gbp: float,
        store: EngineStateStore | None = None,
    ):
        self.max_trade_size_gbp = max_trade_size_gbp
        self.max_daily_loss_gbp = max_daily_loss_gbp
        self.store = store or STATE
        self.daily_loss_gbp = self.store.daily_loss()

    def record_realised_pnl(self, pnl_gbp: float) -> float:
        loss = abs(min(float(pnl_gbp), 0.0))
        self.daily_loss_gbp = self.store.add_daily_loss(loss)
        return self.daily_loss_gbp

    def check_trade(self, trade_value_gbp: float) -> RiskDecision:
        self.daily_loss_gbp = self.store.daily_loss()

        if trade_value_gbp <= 0:
            return RiskDecision(False, "Trade value must be greater than zero.")

        if trade_value_gbp > self.max_trade_size_gbp:
            return RiskDecision(False, "Trade exceeds maximum trade size.")

        if abs(self.daily_loss_gbp) >= self.max_daily_loss_gbp:
            return RiskDecision(False, "Daily loss limit reached.")

        return RiskDecision(True, "Trade allowed.")
