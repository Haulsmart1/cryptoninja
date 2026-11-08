import unittest
from unittest.mock import Mock, patch

import requests

from analysis import analyze_market
from decision.engine import DecisionEngine
from market_data import MarketDataError
from config import settings


class MarketDecisionTests(unittest.TestCase):
    def test_position_sizing_respects_configured_balance(self):
        bullish = {"trend": "Bullish", "confidence": 90, "momentum": "Strong", "price": 50000, "sma20": 49500}
        with patch.object(settings, "starting_balance_gbp", 1000):
            result = DecisionEngine(analyzer=lambda _: bullish).make_decision("BTC-GBP")
        self.assertEqual(result["action"], "BUY")
        self.assertLessEqual(result["position_size_gbp"], 25)

    def test_analysis_uses_requested_product_and_orders_candles(self):
        response = Mock()
        response.json.return_value = [[i, 1, 2, 1, 100 + i, 1] for i in reversed(range(20))]
        with patch("analysis.requests.get", return_value=response) as get:
            result = analyze_market("ETH-GBP")
        self.assertIn("/ETH-GBP/candles", get.call_args.args[0])
        self.assertEqual(result["symbol"], "ETH-GBP")
        self.assertEqual(result["price"], 119)
        self.assertEqual(result["sma20"], 109.5)

    def test_upstream_failure_and_incomplete_candles_are_not_masked_as_hold(self):
        with patch("analysis.requests.get", side_effect=requests.Timeout()):
            with self.assertRaises(MarketDataError):
                analyze_market("BTC-GBP")
        for candles in ([], [[1, 2, 3, 4, float("nan"), 5]] * 20, {"message": "rate limited"}):
            with patch("analysis.requests.get", return_value=Mock(json=lambda: candles)):
                with self.assertRaises(MarketDataError):
                    analyze_market("BTC-GBP")

    def test_bearish_signal_produces_sell_and_invalid_prices_never_produce_buy(self):
        bearish = {"trend": "Bearish", "confidence": 90, "momentum": "Strong", "price": 49000, "sma20": 50000}
        self.assertEqual(DecisionEngine(analyzer=lambda _: bearish).make_decision("BTC-GBP")["action"], "SELL")
        for price in (0, float("nan"), float("inf")):
            result = DecisionEngine(analyzer=lambda _: {**bearish, "trend": "Bullish", "price": price}).make_decision("BTC-GBP")
            self.assertEqual(result["action"], "HOLD")
            self.assertEqual(result["position_size_gbp"], 0)
