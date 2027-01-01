from collections.abc import Callable
from typing import Any

from analysis import analyze_market
from models.decision import TradingDecision
from risk.sizing import (
    calculate_position_size,
    calculate_protective_levels,
    calculate_risk_score,
)


Analyzer = Callable[[str], dict[str, Any]]


class DecisionEngine:
    def __init__(
        self,
        analyzer: Analyzer = analyze_market,
        starting_balance_gbp: float = 10.0,
        max_position_percent: float = 100.0,
        stop_loss_percent: float = 2.0,
        take_profit_percent: float = 4.0,
    ) -> None:
        self.analyzer = analyzer
        self.starting_balance_gbp = starting_balance_gbp
        self.max_position_percent = max_position_percent
        self.stop_loss_percent = stop_loss_percent
        self.take_profit_percent = take_profit_percent

    @staticmethod
    def _number(
        value: Any,
        default: float = 0.0,
    ) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _classify_market_regime(
        trend: str,
        momentum: str,
        price: float,
        sma20: float,
    ) -> str:
        distance_percent = 0.0

        if sma20 > 0:
            distance_percent = (
                abs(price - sma20) / sma20 * 100
            )

        if distance_percent >= 3:
            return "High Volatility"

        normalized_trend = trend.lower()
        normalized_momentum = momentum.lower()

        if (
            normalized_trend == "bullish"
            and normalized_momentum == "strong"
        ):
            return "Bull"

        if (
            normalized_trend == "bearish"
            and normalized_momentum == "strong"
        ):
            return "Bear"

        return "Sideways"

    @staticmethod
    def _choose_action(
        trend: str,
        confidence: float,
        risk_score: int,
    ) -> str:
        if (
            trend == "Bullish"
            and confidence >= 85
            and risk_score <= 50
        ):
            return "BUY"

        if trend == "Bearish" and confidence >= 75:
            return "SELL"

        return "HOLD"

    def make_decision_model(
        self,
        symbol: str,
        account_balance_gbp: float | None = None,
        position_qty: float = 0.0,
    ) -> TradingDecision:
        normalized_symbol = symbol.upper()
        analysis = self.analyzer(normalized_symbol)
        balance = (
            self.starting_balance_gbp
            if account_balance_gbp is None
            else float(account_balance_gbp)
        )

        if analysis.get("strategy_id"):
            return self._strategy_decision(
                normalized_symbol,
                analysis,
                balance,
                position_qty,
            )

        price = self._number(analysis.get("price"))
        sma20 = self._number(analysis.get("sma20"))
        confidence = self._number(
            analysis.get("confidence"),
            50,
        )

        trend = str(
            analysis.get("trend", "Unknown")
        )

        momentum = str(
            analysis.get("momentum", "Unknown")
        )

        market_regime = self._classify_market_regime(
            trend=trend,
            momentum=momentum,
            price=price,
            sma20=sma20,
        )

        risk_score = calculate_risk_score(
            confidence=confidence,
            market_regime=market_regime,
            momentum=momentum,
        )

        action = self._choose_action(
            trend=trend,
            confidence=confidence,
            risk_score=risk_score,
        )

        position_size_gbp = 0.0

        if action == "BUY":
            position_size_gbp = calculate_position_size(
                starting_balance_gbp=balance,
                max_position_percent=self.max_position_percent,
                confidence=confidence,
                risk_score=risk_score,
            )

        stop_loss, take_profit = (
            calculate_protective_levels(
                price=price,
                action=action,
                stop_loss_percent=self.stop_loss_percent,
                take_profit_percent=self.take_profit_percent,
            )
        )

        reasons = [
            str(
                analysis.get(
                    "reason",
                    "No analysis reason supplied.",
                )
            ),
            (
                "Market regime classified as "
                f"{market_regime}."
            ),
            (
                "Risk score calculated at "
                f"{risk_score}/100."
            ),
        ]

        if price > 0 and sma20 > 0:
            relation = (
                "above" if price >= sma20 else "below"
            )
            reasons.append(
                f"Price is {relation} SMA20."
            )

        return TradingDecision(
            symbol=normalized_symbol,
            action=action,
            confidence=round(confidence, 2),
            market_regime=market_regime,
            trend=trend,
            momentum=momentum,
            price=round(price, 2),
            sma20=round(sma20, 2),
            risk_score=risk_score,
            position_size_gbp=position_size_gbp,
            stop_loss=stop_loss,
            take_profit=take_profit,
            reasons=tuple(reasons),
        )

    def _strategy_decision(
        self,
        symbol: str,
        analysis: dict,
        balance: float,
        position_qty: float,
    ) -> TradingDecision:
        price = self._number(analysis.get("price"))
        sma20 = self._number(analysis.get("sma20"))
        confidence = self._number(analysis.get("confidence"), 50)
        trend = str(analysis.get("trend", "Unknown"))
        momentum = str(analysis.get("momentum", "Unknown"))
        action = str(analysis.get("action", "HOLD")).upper()
        target = self._number(analysis.get("target_exposure"))

        if position_qty > 0 and action == "BUY":
            action = "HOLD"
        if position_qty <= 0 and action == "SELL":
            action = "HOLD"

        market_regime = self._classify_market_regime(
            trend=trend,
            momentum=momentum,
            price=price,
            sma20=sma20,
        )
        risk_score = calculate_risk_score(
            confidence=confidence,
            market_regime=market_regime,
            momentum=momentum,
        )
        position_size_gbp = 0.0
        if action == "BUY" and balance > 0:
            raw = max(balance * min(max(target, 0.0), 1.0), 0.0)
            capped = calculate_position_size(
                starting_balance_gbp=balance,
                max_position_percent=self.max_position_percent,
                confidence=max(confidence, 60),
                risk_score=risk_score,
            )
            position_size_gbp = round(min(raw if raw > 0 else capped, capped, balance), 2)

        stop_loss = analysis.get("stop")
        take_profit = None
        if action == "BUY" and stop_loss is None:
            stop_loss, take_profit = calculate_protective_levels(
                price=price,
                action=action,
                stop_loss_percent=self.stop_loss_percent,
                take_profit_percent=self.take_profit_percent,
            )

        reasons = [
            str(analysis.get("reason", "No analysis reason supplied.")),
            f"Strategy {analysis.get('strategy_id')} scored {confidence:.1f}.",
            f"Market regime classified as {market_regime}.",
        ]
        return TradingDecision(
            symbol=symbol,
            action=action,
            confidence=round(confidence, 2),
            market_regime=market_regime,
            trend=trend,
            momentum=momentum,
            price=round(price, 2),
            sma20=round(sma20, 2),
            risk_score=risk_score,
            position_size_gbp=position_size_gbp,
            stop_loss=None if stop_loss is None else round(float(stop_loss), 2),
            take_profit=take_profit,
            reasons=tuple(reasons),
        )

    def make_decision(
        self,
        symbol: str,
        account_balance_gbp: float | None = None,
        position_qty: float = 0.0,
    ) -> dict:
        return self.make_decision_model(
            symbol,
            account_balance_gbp=account_balance_gbp,
            position_qty=position_qty,
        ).to_dict()


_default_engine = DecisionEngine()


def make_decision(
    symbol: str,
    account_balance_gbp: float | None = None,
    position_qty: float = 0.0,
) -> dict:
    return _default_engine.make_decision(
        symbol,
        account_balance_gbp=account_balance_gbp,
        position_qty=position_qty,
    )
