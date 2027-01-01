#!/usr/bin/env python3
"""Download Coinbase public candles into the local gitignored cache."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "services" / "trading-engine"
sys.path.insert(0, str(ROOT))

from marketdata.candles import DEFAULT_PRODUCTS, download_ohlcv, resample_ohlcv, CandleCache


STARTS = {
    "BTC-GBP": datetime(2016, 1, 1, tzinfo=timezone.utc),
    "ETH-GBP": datetime(2019, 1, 1, tzinfo=timezone.utc),
    "SOL-GBP": datetime(2021, 6, 1, tzinfo=timezone.utc),
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--products", nargs="+", default=list(DEFAULT_PRODUCTS))
    parser.add_argument("--timeframes", nargs="+", default=["1d", "1h"])
    args = parser.parse_args()

    cache = CandleCache()
    end = datetime.now(timezone.utc)
    for product in args.products:
        start = STARTS.get(product, datetime(2019, 1, 1, tzinfo=timezone.utc))
        for timeframe in args.timeframes:
            print(f"Downloading {product} {timeframe} from {start.date()}...")
            frame = download_ohlcv(product, timeframe=timeframe, start=start, end=end)
            path = cache.save(product, timeframe, frame)
            print(f"  {len(frame)} bars -> {path}")
            if timeframe == "1h" and not frame.empty:
                four_hour = resample_ohlcv(frame, "4h")  # hour alias still accepted by pandas
                four_path = cache.save(product, "4h", four_hour)
                print(f"  {len(four_hour)} 4h bars -> {four_path}")


if __name__ == "__main__":
    main()
