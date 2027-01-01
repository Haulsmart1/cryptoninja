import unittest

from marketdata.candles import load_fixture
from research.backtest import BacktestConfig, buy_and_hold_signal, cash_signal, run_backtest
from research.indicators import add_research_features
from research.metrics import summarise_backtest
from research.strategies import TrendParams, make_trend_signal


class BacktestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frame = add_research_features(load_fixture())

    def test_cash_pays_no_fees_and_keeps_capital(self):
        result = run_backtest(self.frame, cash_signal, warmup=200)
        summary = summarise_backtest(result)
        self.assertEqual(summary["trades"], 0)
        self.assertEqual(summary["fees_paid"], 0)
        self.assertAlmostEqual(summary["final_equity"], 10_000, places=6)

    def test_buy_and_hold_pays_entry_fee_and_stays_long(self):
        result = run_backtest(self.frame, buy_and_hold_signal, warmup=200)
        buys = [trade for trade in result["trades"] if trade["side"] == "buy"]
        self.assertEqual(len(buys), 1)
        self.assertGreater(result["fees_paid"], 0)
        self.assertGreater(result["quantity"], 0)

    def test_next_bar_execution_does_not_fill_on_signal_bar(self):
        seen = {"first_signal_index": None}

        def signal(history, i, state):
            if seen["first_signal_index"] is None:
                seen["first_signal_index"] = i
            return {"target_exposure": 1.0, "reason": "test"}

        result = run_backtest(self.frame, signal, warmup=200)
        first_buy = next(trade for trade in result["trades"] if trade["side"] == "buy")
        signal_time = str(self.frame.index[seen["first_signal_index"]])
        self.assertNotEqual(first_buy["time"], signal_time)

    def test_fees_and_slippage_reduce_equity_versus_frictionless(self):
        honest = run_backtest(
            self.frame,
            buy_and_hold_signal,
            config=BacktestConfig(fee_rate=0.012, slippage_rate=0.0005),
            warmup=200,
        )
        cheap = run_backtest(
            self.frame,
            buy_and_hold_signal,
            config=BacktestConfig(fee_rate=0.0, slippage_rate=0.0),
            warmup=200,
        )
        self.assertLess(honest["equity"].iloc[-1], cheap["equity"].iloc[-1])

    def test_trend_strategy_is_long_only_and_tracks_exposure(self):
        result = run_backtest(
            self.frame,
            make_trend_signal(TrendParams()),
            warmup=200,
        )
        self.assertTrue((result["exposure"] >= 0).all())
        self.assertTrue((result["exposure"] <= 1).all())
        for trade in result["trades"]:
            self.assertIn(trade["side"], {"buy", "sell"})
            self.assertGreater(trade["quantity"], 0)

    def test_min_order_blocks_tiny_account_noise(self):
        result = run_backtest(
            self.frame,
            buy_and_hold_signal,
            config=BacktestConfig(starting_cash=0.5, min_order_gbp=0.72),
            warmup=200,
        )
        self.assertEqual(result["trades"], [])
        self.assertAlmostEqual(result["cash"], 0.5)


if __name__ == "__main__":
    unittest.main()
