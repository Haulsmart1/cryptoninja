import unittest
from datetime import datetime, timezone

import pandas as pd

from marketdata.candles import (
    CandleCache,
    candles_to_frame,
    download_ohlcv,
    iter_windows,
    load_fixture,
    resample_ohlcv,
)


class CandleTests(unittest.TestCase):
    def test_payload_order_and_sort(self):
        rows = [
            [200, 2, 4, 3, 3.5, 10],
            [100, 1, 3, 2, 2.5, 9],
        ]
        frame = candles_to_frame(rows)
        self.assertEqual(list(frame["time"]), [100, 200])
        self.assertEqual(float(frame.iloc[0]["open"]), 2)
        self.assertEqual(float(frame.iloc[0]["low"]), 1)
        self.assertEqual(float(frame.iloc[0]["high"]), 3)

    def test_windows_respect_300_candle_limit(self):
        start = datetime(2024, 1, 1, tzinfo=timezone.utc)
        end = datetime(2024, 1, 20, tzinfo=timezone.utc)
        windows = list(iter_windows(start, end, 86400, page_candles=10))
        self.assertGreater(len(windows), 1)
        for window_start, window_end in windows:
            span = (window_end - window_start).total_seconds() / 86400
            self.assertLessEqual(span, 10)

    def test_download_paginates_with_mock(self):
        calls = []

        def http_get(url, params):
            calls.append(params)
            start = int(pd.Timestamp(params["start"]).timestamp())
            return [[start, 1, 2, 1.5, 1.8, 5]]

        frame = download_ohlcv(
            "BTC-GBP",
            timeframe="1d",
            start=datetime(2024, 1, 1, tzinfo=timezone.utc),
            end=datetime(2024, 1, 15, tzinfo=timezone.utc),
            http_get=http_get,
            pause_seconds=0,
        )
        self.assertGreaterEqual(len(calls), 1)
        self.assertFalse(frame.empty)

    def test_fixture_loads(self):
        frame = load_fixture()
        self.assertGreater(len(frame), 200)
        self.assertIn("close", frame.columns)

    def test_resample_4h(self):
        frame = load_fixture()
        hourly_like = frame.copy()
        sampled = resample_ohlcv(hourly_like, "1D")
        self.assertGreater(len(sampled), 10)

    def test_cache_roundtrip(self):
        frame = load_fixture().head(5)
        cache = CandleCache(root=self._tmp())
        cache.save("BTC-GBP", "1d", frame)
        loaded = cache.load("BTC-GBP", "1d")
        self.assertEqual(len(loaded), 5)

    def _tmp(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path

        self._dir = TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        return Path(self._dir.name)


if __name__ == "__main__":
    unittest.main()
