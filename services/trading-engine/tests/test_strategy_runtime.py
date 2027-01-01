import unittest

from marketdata.candles import load_fixture
from strategies.runtime import evaluate_frame, load_chosen_strategy


class StrategyRuntimeTests(unittest.TestCase):
    def test_runtime_returns_real_confidence_and_rsi(self):
        frame = load_fixture()
        decision = evaluate_frame(frame, "BTC-GBP")
        payload = decision.to_analysis_dict()
        self.assertIn(payload["action"], {"BUY", "SELL", "HOLD"})
        self.assertGreaterEqual(payload["confidence"], 0)
        self.assertLessEqual(payload["confidence"], 100)
        self.assertGreaterEqual(payload["rsi"], 0)
        self.assertLessEqual(payload["rsi"], 100)
        self.assertTrue(payload["reason"])
        self.assertNotEqual(payload["confidence"], 88)
        self.assertNotEqual(payload["confidence"], 54)

    def test_open_position_does_not_repeat_buy(self):
        frame = load_fixture()
        flat = evaluate_frame(frame, "BTC-GBP", position_qty=0.0)
        long = evaluate_frame(frame, "BTC-GBP", position_qty=0.01, peak_price=flat.price)
        if flat.action == "BUY":
            self.assertIn(long.action, {"HOLD", "SELL"})
        self.assertNotEqual(long.action, "BUY")

    def test_chosen_strategy_file_loads(self):
        cfg = load_chosen_strategy()
        self.assertIn("strategy_id", cfg)
        self.assertEqual(cfg["decision_timeframe"], "1d")


if __name__ == "__main__":
    unittest.main()
