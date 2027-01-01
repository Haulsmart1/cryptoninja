"""Download and cache Coinbase Exchange public OHLCV candles.

The public endpoint returns at most 300 candles per request, newest first,
as ``[time, low, high, open, close, volume]``. This module paginates, sorts,
deduplicates, and writes CSV caches that stay out of git.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable

import pandas as pd
import requests

EXCHANGE_CANDLES_URL = (
    "https://api.exchange.coinbase.com/products/{product_id}/candles"
)
GRANULARITY_SECONDS = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "6h": 21600,
    "1d": 86400,
}
MAX_CANDLES_PER_REQUEST = 300
PAGE_CANDLES = 299
DEFAULT_PRODUCTS = ("BTC-GBP", "ETH-GBP", "SOL-GBP")
DEFAULT_TIMEFRAMES = ("1h", "1d")
USER_AGENT = "cryptoninja-research/2.0"

PACKAGE_DIR = Path(__file__).resolve().parent
ENGINE_DIR = PACKAGE_DIR.parent
CACHE_DIR = ENGINE_DIR / "data" / "cache"
FIXTURE_DIR = ENGINE_DIR / "tests" / "fixtures"

HttpGet = Callable[[str, dict], list]


class CandleDownloadError(RuntimeError):
    """Raised when the public candles API cannot be read."""


def _utc(value: datetime | str | int | float) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def granularity_seconds(timeframe: str | int) -> int:
    if isinstance(timeframe, int):
        if timeframe not in GRANULARITY_SECONDS.values():
            raise ValueError(f"Unsupported granularity: {timeframe}")
        return timeframe
    key = str(timeframe).strip().lower()
    if key not in GRANULARITY_SECONDS:
        raise ValueError(f"Unsupported timeframe: {timeframe}")
    return GRANULARITY_SECONDS[key]


def default_http_get(url: str, params: dict) -> list:
    response = requests.get(
        url,
        params=params,
        timeout=20,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    if response.status_code != 200:
        raise CandleDownloadError(
            f"Coinbase candles HTTP {response.status_code}: {response.text[:200]}"
        )
    payload = response.json()
    if not isinstance(payload, list):
        raise CandleDownloadError(f"Unexpected candles payload: {payload}")
    return payload


def candles_to_frame(rows: Iterable) -> pd.DataFrame:
    records = []
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) < 6:
            continue
        records.append(
            {
                "time": int(row[0]),
                "low": float(row[1]),
                "high": float(row[2]),
                "open": float(row[3]),
                "close": float(row[4]),
                "volume": float(row[5]),
            }
        )
    if not records:
        return pd.DataFrame(
            columns=["time", "open", "high", "low", "close", "volume"]
        )
    frame = pd.DataFrame.from_records(records)
    frame = frame.drop_duplicates(subset=["time"]).sort_values("time")
    frame["timestamp"] = pd.to_datetime(frame["time"], unit="s", utc=True)
    frame = frame.set_index("timestamp")
    return frame[["time", "open", "high", "low", "close", "volume"]]


def iter_windows(
    start: datetime,
    end: datetime,
    granularity: int,
    page_candles: int = PAGE_CANDLES,
) -> Iterable[tuple[datetime, datetime]]:
    if end <= start:
        return
    step = timedelta(seconds=granularity * page_candles)
    cursor = start
    while cursor < end:
        window_end = min(cursor + step, end)
        yield cursor, window_end
        cursor = window_end


def download_ohlcv(
    product_id: str,
    timeframe: str | int = "1d",
    start: datetime | str | None = None,
    end: datetime | str | None = None,
    http_get: HttpGet | None = None,
    pause_seconds: float = 0.25,
    max_pages: int | None = None,
) -> pd.DataFrame:
    getter = http_get or default_http_get
    granularity = granularity_seconds(timeframe)
    end_dt = _utc(end or datetime.now(timezone.utc))
    start_dt = _utc(start or (end_dt - timedelta(days=365 * 8)))
    url = EXCHANGE_CANDLES_URL.format(product_id=product_id.upper())

    collected: list = []
    pages = 0
    for window_start, window_end in iter_windows(start_dt, end_dt, granularity):
        params = {
            "granularity": granularity,
            "start": window_start.isoformat().replace("+00:00", "Z"),
            "end": window_end.isoformat().replace("+00:00", "Z"),
        }
        rows = getter(url, params)
        collected.extend(rows)
        pages += 1
        if max_pages is not None and pages >= max_pages:
            break
        if pause_seconds > 0 and http_get is None:
            time.sleep(pause_seconds)

    frame = candles_to_frame(collected)
    if frame.empty:
        return frame
    start_ts = pd.Timestamp(start_dt)
    end_ts = pd.Timestamp(end_dt)
    return frame.loc[(frame.index >= start_ts) & (frame.index <= end_ts)]


def resample_ohlcv(frame: pd.DataFrame, rule: str = "4h") -> pd.DataFrame:
    if frame.empty:
        return frame.copy()
    sampled = frame.resample(rule, label="left", closed="left").agg(
        {
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum",
        }
    )
    sampled = sampled.dropna(subset=["open", "high", "low", "close"])
    sampled["time"] = (sampled.index.view("int64") // 10**9).astype(int)
    return sampled[["time", "open", "high", "low", "close", "volume"]]


@dataclass
class CandleCache:
    root: Path = CACHE_DIR

    def path_for(self, product_id: str, timeframe: str) -> Path:
        safe_product = product_id.upper().replace("/", "-")
        return self.root / f"{safe_product}_{timeframe}.csv"

    def save(self, product_id: str, timeframe: str, frame: pd.DataFrame) -> Path:
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.path_for(product_id, timeframe)
        out = frame.copy()
        if "timestamp" not in out.columns:
            out = out.reset_index()
        out.to_csv(path, index=False)
        return path

    def load(self, product_id: str, timeframe: str) -> pd.DataFrame:
        path = self.path_for(product_id, timeframe)
        if not path.exists():
            raise FileNotFoundError(path)
        frame = pd.read_csv(path)
        frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True)
        frame = frame.set_index("timestamp").sort_index()
        return frame[["time", "open", "high", "low", "close", "volume"]]


def load_ohlcv(
    product_id: str,
    timeframe: str = "1d",
    cache: CandleCache | None = None,
    refresh: bool = False,
    start: datetime | str | None = None,
    end: datetime | str | None = None,
    http_get: HttpGet | None = None,
) -> pd.DataFrame:
    store = cache or CandleCache()
    if not refresh:
        try:
            cached = store.load(product_id, timeframe)
            if not cached.empty:
                return cached
        except FileNotFoundError:
            pass
    frame = download_ohlcv(
        product_id,
        timeframe=timeframe,
        start=start,
        end=end,
        http_get=http_get,
        pause_seconds=0.0 if http_get is not None else 0.25,
    )
    if not frame.empty:
        store.save(product_id, timeframe, frame)
    return frame


def load_fixture(name: str = "btc_gbp_1d_sample.csv") -> pd.DataFrame:
    path = FIXTURE_DIR / name
    frame = pd.read_csv(path)
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True)
    return frame.set_index("timestamp").sort_index()
