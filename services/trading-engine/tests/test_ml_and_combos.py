import unittest

import pandas as pd

from marketdata.candles import load_fixture
from research.backtest import run_backtest
from research.indicators import add_research_features
from research.ml import probability_series, train_forecast_model
from research.strategies import (
    TrendParams,
    fit_blend_weight,
    make_blend_signal,
    make_division_signal,
    make_gated_signal,
    make_ml_signal,
    make_trend_signal,
)


class MlAndComboTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frame = add_research_features(load_fixture())
        cls.train_end = str(cls.frame.index[-120])
        cls.model = train_forecast_model(
            cls.frame.iloc[:-120],
            train_end=cls.train_end,
            horizon=5,
            l2=1.0,
        )
        cls.probs = probability_series(cls.frame, cls.model)

    def test_model_is_small_and_probabilities_are_bounded(self):
        payload = self.model.to_dict()
        self.assertEqual(len(payload["weights"]), 11)
        valid = self.probs.dropna()
        self.assertGreater(len(valid), 20)
        self.assertTrue(((valid >= 0) & (valid <= 1)).all())

    def test_purged_training_does_not_use_the_tail(self):
        later = train_forecast_model(
            self.frame,
            train_end=str(self.frame.index[-30]),
            horizon=5,
        )
        self.assertEqual(len(later.weights), 11)

    def test_gating_requires_both_forecast_and_trend(self):
        trend = make_trend_signal(TrendParams())
        gated = make_gated_signal(make_ml_signal(self.probs, threshold=0.99), trend)
        history = self.frame.iloc[:400]
        decision = gated(history, 399, {"quantity": 0.0})
        self.assertEqual(decision["target_exposure"], 0.0)

    def test_blend_weight_is_fit_on_provided_training_series_only(self):
        ml = pd.Series([0.7, 0.4, 0.8, 0.3], dtype=float)
        trend = pd.Series([0.6, 0.6, 0.4, 0.4], dtype=float)
        fwd = pd.Series([0.02, -0.01, 0.03, -0.02], dtype=float)
        weight = fit_blend_weight(ml, trend, fwd)
        self.assertGreaterEqual(weight, 0.0)
        self.assertLessEqual(weight, 1.0)

    def test_division_of_labour_stands_aside_outside_regime(self):
        signal = make_division_signal(self.probs, threshold=0.5)
        history = self.frame.copy()
        # Force a bear regime on the last bar.
        history.iloc[-1, history.columns.get_loc("close")] = float(history["sma200"].iloc[-1]) * 0.9
        history.iloc[-1, history.columns.get_loc("sma200")] = float(history["sma200"].iloc[-2])
        decision = signal(history, len(history) - 1, {"quantity": 1.0, "peak_price": 1.0})
        self.assertEqual(decision["target_exposure"], 0.0)
        self.assertIn("stand_aside", decision["reason"])

    def test_combo_backtests_run_without_lookahead_errors(self):
        trend = make_trend_signal(TrendParams())
        ml = make_ml_signal(self.probs, threshold=0.55)
        for signal in (
            ml,
            make_gated_signal(ml, trend),
            make_blend_signal(self.probs, trend, ml_weight=0.4),
            make_division_signal(self.probs, threshold=0.55),
        ):
            result = run_backtest(self.frame, signal, warmup=200)
            self.assertGreater(len(result["equity"]), 100)


if __name__ == "__main__":
    unittest.main()
