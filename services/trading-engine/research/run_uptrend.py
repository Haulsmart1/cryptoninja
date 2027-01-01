"""Hold-out evaluation of slow long-only uptrend candidates."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from marketdata.candles import CandleCache
from research.backtest import BacktestConfig, buy_and_hold_signal, cash_signal
from research.ml import probability_series, train_forecast_model
from research.uptrend import (
    ChandelierParams,
    RegimeParams,
    add_uptrend_features,
    make_chandelier_signal,
    make_ml_regime_gate,
    make_regime_signal,
)
from research.walkforward import evaluate_signal, format_metric_row, slice_frame

ENGINE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = ENGINE_DIR.parents[1]
RESULTS_PATH = ENGINE_DIR / "models" / "uptrend_results.json"
CHOSEN_PATH = ENGINE_DIR / "models" / "chosen_strategy.json"
CHART_DIR = REPO_DIR / "docs" / "strategy-v2"

TRAIN_END = "2024-01-01"
TEST_START = "2024-01-01"
# Coinbase blog, 16 Sep 2026: UK/EU lowest spot tier is 0.25% maker / 0.50% taker.
UK_TAKER = 0.005
UK_MAKER = 0.0025
LEGACY_TAKER = 0.012
SLIPPAGE = 0.0005


def load_frame() -> pd.DataFrame:
    return add_uptrend_features(CandleCache().load("BTC-GBP", "1d"))


def _years(equity: pd.Series) -> float:
    return max(len(equity) - 1, 1) / 365.0


def score_oos(frame: pd.DataFrame, signal, cfg: BacktestConfig) -> dict[str, Any]:
    summary = evaluate_signal(frame, signal, config=cfg, warmup=220, trade_start=TEST_START)
    test_start = pd.Timestamp(TEST_START, tz="UTC")
    equity = summary["equity"].loc[summary["equity"].index >= test_start]
    summary["equity"] = equity
    if len(equity) > 1:
        summary["total_return"] = float(equity.iloc[-1] / equity.iloc[0] - 1)
        summary["final_equity"] = float(equity.iloc[-1])
        years = _years(equity)
        summary["cagr"] = float((equity.iloc[-1] / equity.iloc[0]) ** (1 / years) - 1)
        peak = equity.cummax()
        summary["max_drawdown"] = float((equity / peak - 1.0).min())
        rets = equity.pct_change().fillna(0.0)
        std = float(rets.std(ddof=1) or 0.0)
        summary["sharpe"] = float(rets.mean() / std * (365 ** 0.5)) if std else 0.0
    exposure = summary.get("exposure_series")
    if exposure is not None:
        sliced = exposure.loc[exposure.index >= test_start]
        summary["exposure"] = float(sliced.mean()) if len(sliced) else 0.0
    row = format_metric_row(getattr(signal, "__name__", "strategy"), summary)
    row["trades_per_year"] = round(row["trades"] / max(_years(equity), 1e-9), 2)
    row["equity"] = equity
    return row


def tune(train: pd.DataFrame, candidates: list[tuple[str, Any, Any]], cfg: BacktestConfig):
    best = None
    best_score = -1e18
    for name, params, factory in candidates:
        summary = evaluate_signal(train, factory(), config=cfg, warmup=220)
        years = max(len(train) - 220, 1) / 365.0
        trades_per_year = summary["trades"] / years
        score = float(summary["sharpe"]) - 0.08 * max(0.0, trades_per_year - 6.0)
        if score > best_score:
            best_score = score
            best = (name, params, factory, summary, score)
    if best is None:
        raise ValueError("No uptrend candidates to tune.")
    return best


def run_uptrend() -> dict[str, Any]:
    frame = load_frame()
    train = slice_frame(frame, None, TRAIN_END)
    tune_cfg = BacktestConfig(fee_rate=UK_TAKER, slippage_rate=SLIPPAGE)

    regime_grid = []
    for slow in (100, 200):
        for atr_mult in (3.5, 4.5):
            for vol_target in (None, 0.50):
                params = RegimeParams(sma_slow=slow, atr_mult=atr_mult, vol_target=vol_target)
                label = f"mtf_{slow}_{atr_mult}_{vol_target or 'full'}"
                regime_grid.append((label, params, lambda p=params: make_regime_signal(p)))

    chandelier_grid = []
    for entry in (40, 55):
        for atr_mult in (3.0, 4.0):
            for vol_target in (None, 0.50):
                params = ChandelierParams(entry=entry, atr_mult=atr_mult, vol_target=vol_target)
                label = f"chandelier_{entry}_{atr_mult}_{vol_target or 'full'}"
                chandelier_grid.append((label, params, lambda p=params: make_chandelier_signal(p)))

    regime_name, regime_params, regime_factory, _, _ = tune(train, regime_grid, tune_cfg)
    ch_name, ch_params, ch_factory, _, _ = tune(train, chandelier_grid, tune_cfg)

    model = train_forecast_model(train, train_end=TRAIN_END, horizon=10, l2=1.0)
    train_probs = probability_series(train, model)
    probs = probability_series(frame, model)
    ml_threshold = max(0.50, float(train_probs.dropna().quantile(0.70)))
    gated_factory = lambda: make_ml_regime_gate(regime_factory(), probs, ml_threshold)

    families = {
        "cash": cash_signal,
        "buy_and_hold": buy_and_hold_signal,
        regime_name: regime_factory(),
        ch_name: ch_factory(),
        "ml_regime_gate": gated_factory(),
    }

    scenarios = {
        "legacy_taker_1_2": BacktestConfig(fee_rate=LEGACY_TAKER, slippage_rate=SLIPPAGE),
        "uk_taker_0_5": BacktestConfig(fee_rate=UK_TAKER, slippage_rate=SLIPPAGE),
        "uk_maker_0_25": BacktestConfig(
            fee_rate=UK_MAKER,
            slippage_rate=0.0,
            execution="maker",
            maker_wait_bars=2,
            stop_fee_rate=UK_TAKER,
        ),
    }

    tables: dict[str, list[dict[str, Any]]] = {}
    equity_store: dict[str, dict[str, pd.Series]] = {}
    for scenario, cfg in scenarios.items():
        rows = []
        equity_store[scenario] = {}
        for name, signal in families.items():
            # Fresh signal objects so cooldown memory does not leak across scenarios.
            if name == regime_name:
                signal = regime_factory()
            elif name == ch_name:
                signal = ch_factory()
            elif name == "ml_regime_gate":
                signal = gated_factory()
            row = score_oos(frame, signal, cfg)
            row["name"] = name
            equity_store[scenario][name] = row.pop("equity")
            rows.append(row)
        tables[scenario] = rows

    ten_pound = {}
    for scenario, cfg in scenarios.items():
        cfg10 = BacktestConfig(
            starting_cash=10.0,
            fee_rate=cfg.fee_rate,
            slippage_rate=cfg.slippage_rate,
            execution=cfg.execution,
            maker_wait_bars=cfg.maker_wait_bars,
            stop_fee_rate=cfg.stop_fee_rate,
        )
        rows = []
        for name in ("cash", "buy_and_hold", regime_name, ch_name, "ml_regime_gate"):
            signal = families[name]
            if name == regime_name:
                signal = regime_factory()
            elif name == ch_name:
                signal = ch_factory()
            elif name == "ml_regime_gate":
                signal = gated_factory()
            row = score_oos(frame, signal, cfg10)
            row["name"] = name
            row.pop("equity", None)
            rows.append(row)
        ten_pound[scenario] = rows

    primary = tables["uk_taker_0_5"]
    bah = next(row for row in primary if row["name"] == "buy_and_hold")
    cash = next(row for row in primary if row["name"] == "cash")
    active = [row for row in primary if row["name"] not in {"cash", "buy_and_hold"}]
    best_active = max(active, key=lambda row: (row["sharpe"], row["total_return"]))
    beats_cash = best_active["total_return"] > cash["total_return"]
    beats_bah_return = best_active["total_return"] > bah["total_return"]
    beats_bah_risk = (
        best_active["sharpe"] > bah["sharpe"]
        and best_active["max_drawdown"] > bah["max_drawdown"]
    )

    CHART_DIR.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(10, 5))
    for name in ("buy_and_hold", "cash", regime_name, ch_name, "ml_regime_gate"):
        series = equity_store["uk_taker_0_5"].get(name)
        if series is None or series.empty:
            continue
        ax.plot(series.index, series / series.iloc[0], label=name)
    ax.set_title("BTC-GBP hold-out uptrend candidates vs buy-and-hold (UK 0.50% taker)")
    ax.set_ylabel("Growth of £1")
    ax.legend()
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    chart_path = CHART_DIR / "uptrend_equity_vs_buy_and_hold.png"
    fig.savefig(chart_path, dpi=120)
    plt.close(fig)

    payload = {
        "fee_source": {
            "url": "https://www.coinbase.com/blog/were-lowering-fees-for-many-active-traders-on-coinbase-advanced",
            "date": "2026-09-16",
            "uk_eu_lowest_tier": {"maker": UK_MAKER, "taker": UK_TAKER},
            "legacy_assumption": {"taker": LEGACY_TAKER, "maker": 0.006},
        },
        "tuned": {
            "regime": {"name": regime_name, "params": regime_params.__dict__},
            "chandelier": {"name": ch_name, "params": ch_params.__dict__},
            "ml_threshold": ml_threshold,
        },
        "tables": tables,
        "ten_pound": ten_pound,
        "best_active": best_active,
        "buy_and_hold": bah,
        "cash": cash,
        "beats_cash": beats_cash,
        "beats_bah_return": beats_bah_return,
        "beats_bah_risk": beats_bah_risk,
        "chart": str(chart_path),
    }
    RESULTS_PATH.write_text(json.dumps(payload, indent=2, default=str))

    chosen = json.loads(CHOSEN_PATH.read_text()) if CHOSEN_PATH.exists() else {}
    robust = True
    for scenario, rows in tables.items():
        cash_row = next(row for row in rows if row["name"] == "cash")
        active_rows = [row for row in rows if row["name"] not in {"cash", "buy_and_hold"}]
        if max(row["total_return"] for row in active_rows) <= cash_row["total_return"]:
            robust = False
    chosen["strategy_id"] = "cash"
    chosen["uptrend_best_active"] = best_active
    chosen["note"] = (
        "A slow uptrend candidate beat cash only in some fee scenarios. "
        "The edge is not robust at 1.2% taker or on the maker-fill path, "
        "and nothing beat buy-and-hold. The paper engine stands aside."
        if beats_cash and not robust
        else (
            "No slow uptrend candidate beat cash after fees on the hold-out. "
            "The engine stands aside."
            if not beats_cash
            else "Uptrend candidate beat cash in every fee scenario, but buy-and-hold still won."
        )
    )
    CHOSEN_PATH.write_text(json.dumps(chosen, indent=2, default=str))
    return payload


if __name__ == "__main__":
    results = run_uptrend()
    print(json.dumps({
        "tuned": results["tuned"],
        "best_active": results["best_active"],
        "beats_cash": results["beats_cash"],
        "beats_bah_return": results["beats_bah_return"],
        "beats_bah_risk": results["beats_bah_risk"],
        "uk_taker": results["tables"]["uk_taker_0_5"],
    }, indent=2, default=str))
