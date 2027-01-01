import unittest

import pandas as pd

from marketdata.candles import load_fixture
from research.backtest import BacktestConfig, run_backtest
from research.uptrend import (
    ChandelierParams,
    RegimeParams,
    add_uptrend_features,
    make_chandelier_signal,
    make_ml_regime_gate,
    make_regime_signal,
)


class UptrendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frame = add_uptrend_features(load_fixture())

    def test_weekly_features_use_completed_weeks_only(self):
        row = self.frame.dropna(subset=["weekly_close"]).iloc[-1]
        week_end = self.frame.resample("W-SUN")["close"].last().dropna()
        completed = week_end[week_end.index < row.name]
        self.assertFalse(completed.empty)
        self.assertAlmostEqual(float(row["weekly_close"]), float(completed.iloc[-1]))
        sunday = self.frame.loc["2026-12-27"]
        self.assertAlmostEqual(float(sunday["weekly_close"]), float(week_end.loc["2026-12-20"]))

    def test_regime_and_chandelier_are_long_only_and_low_turnover(self):
        for signal in (
            make_regime_signal(RegimeParams()),
            make_chandelier_signal(ChandelierParams()),
        ):
            result = run_backtest(self.frame, signal, warmup=220)
            buys = [trade for trade in result["trades"] if trade["side"] == "buy"]
            years = max(len(self.frame) - 220, 1) / 365
            self.assertLessEqual(len(buys) / years, 12)
            self.assertTrue((result["exposure"] >= 0).all())
            self.assertTrue((result["exposure"] <= 1).all())

    def test_ml_gate_cannot_enter_without_regime(self):
        probs = pd.Series(0.99, index=self.frame.index)
        gated = make_ml_regime_gate(make_regime_signal(RegimeParams()), probs, 0.5)
        history = self.frame.copy()
        history.iloc[-1, history.columns.get_loc("close")] = float(history["sma200"].iloc[-1]) * 0.8
        decision = gated(history, len(history) - 1, {"quantity": 0.0, "bars_held": 0})
        self.assertEqual(decision["target_exposure"], 0.0)

    def test_maker_path_can_miss_when_price_never_trades_through_limit(self):
        frame = self.frame.iloc[:230].copy()

        def always_long(history, i, state):
            return {"target_exposure": 1.0, "reason": "test"}

        # After the first signal, gap up and never trade back to the resting bid.
        signal_close = float(frame["close"].iloc[220])
        for idx in range(221, len(frame)):
            frame.iloc[idx, frame.columns.get_loc("open")] = signal_close * 1.05
            frame.iloc[idx, frame.columns.get_loc("low")] = signal_close * 1.04
            frame.iloc[idx, frame.columns.get_loc("high")] = signal_close * 1.06
            frame.iloc[idx, frame.columns.get_loc("close")] = signal_close * 1.05
        result = run_backtest(
            frame,
            always_long,
            config=BacktestConfig(execution="maker", fee_rate=0.0025, maker_wait_bars=2),
            warmup=220,
        )
        self.assertEqual(result["trades"], [])
        self.assertEqual(result["quantity"], 0.0)


if __name__ == "__main__":
    unittest.main()
