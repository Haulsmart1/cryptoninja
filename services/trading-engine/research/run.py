"""Offline research runner: download-free if cache exists, writes results JSON."""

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
from research.indicators import add_research_features
from research.ml import probability_series, train_forecast_model
from research.strategies import (
    DonchianParams,
    TrendParams,
    TsmomParams,
    fit_blend_weight,
    make_blend_signal,
    make_division_signal,
    make_donchian_signal,
    make_gated_signal,
    make_mean_reversion_signal,
    make_ml_signal,
    make_trend_signal,
    make_tsmom_signal,
)
from research.walkforward import evaluate_signal, format_metric_row, slice_frame, tune_on_train

ENGINE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = ENGINE_DIR.parents[1]
RESULTS_PATH = ENGINE_DIR / "models" / "research_results.json"
CHOSEN_PATH = ENGINE_DIR / "models" / "chosen_strategy.json"
CHART_DIR = REPO_DIR / "docs" / "strategy-v2"

TRAIN_END = "2024-01-01"
TEST_START = "2024-01-01"


def load_daily(product: str = "BTC-GBP") -> pd.DataFrame:
    cache = CandleCache()
    frame = cache.load(product, "1d")
    return add_research_features(frame)


def _trend_candidates():
    rows = []
    for fast in (20, 50):
        for slow in (100, 200):
            for atr_mult in (2.5, 3.5):
                params = TrendParams(sma_fast=fast, sma_slow=slow, atr_mult=atr_mult)
                rows.append(
                    (
                        f"trend_{fast}_{slow}_{atr_mult}",
                        params,
                        lambda p=params: make_trend_signal(p),
                    )
                )
    return rows


def _tsmom_candidates():
    rows = []
    for lookback in (60, 120):
        for vol_target in (0.15, 0.25):
            params = TsmomParams(lookback=lookback, vol_target=vol_target)
            rows.append(
                (
                    f"tsmom_{lookback}_{vol_target}",
                    params,
                    lambda p=params: make_tsmom_signal(p),
                )
            )
    return rows


def _donchian_candidates():
    rows = []
    for entry, exit_ in ((20, 10), (55, 20)):
        params = DonchianParams(entry=entry, exit=exit_)
        rows.append(
            (
                f"donchian_{entry}_{exit_}",
                params,
                lambda p=params: make_donchian_signal(p),
            )
        )
    return rows


def _trend_scores(frame: pd.DataFrame, signal_fn) -> pd.Series:
    scores = []
    index = []
    dummy = {"quantity": 0.0}
    for i in range(len(frame)):
        history = frame.iloc[: i + 1]
        decision = signal_fn(history, i, dummy)
        scores.append(float(decision.get("score") or 0.0))
        index.append(frame.index[i])
    return pd.Series(scores, index=index)


def run_research(product: str = "BTC-GBP") -> dict[str, Any]:
    frame = load_daily(product)
    train = slice_frame(frame, None, TRAIN_END)
    # Keep warmup history in the test slice by starting earlier, then scoring from TEST_START.
    test = frame.loc[frame.index >= pd.Timestamp("2023-01-01", tz="UTC")]
    cfg = BacktestConfig()
    ten_pound = BacktestConfig(starting_cash=10.0)

    trend_name, trend_params, _ = tune_on_train(train, _trend_candidates(), cfg)
    tsmom_name, tsmom_params, _ = tune_on_train(train, _tsmom_candidates(), cfg)
    donchian_name, donchian_params, _ = tune_on_train(train, _donchian_candidates(), cfg)

    model = train_forecast_model(train, train_end=TRAIN_END, horizon=10, l2=1.0)
    train_probs = probability_series(train, model)
    test_probs = probability_series(frame, model)
    train_prob_cut = float(train_probs.dropna().quantile(0.70))
    ml_threshold = max(0.50, train_prob_cut)

    trend_fn = make_trend_signal(trend_params)
    ml_fn = make_ml_signal(test_probs, threshold=ml_threshold)
    gated_fn = make_gated_signal(ml_fn, trend_fn)

    train_trend_scores = _trend_scores(train, trend_fn)
    fwd = train["close"].pct_change().shift(-1)
    blend_weight = fit_blend_weight(train_probs, train_trend_scores, fwd)
    blend_fn = make_blend_signal(test_probs, trend_fn, ml_weight=blend_weight)
    division_fn = make_division_signal(test_probs, threshold=ml_threshold, atr_mult=trend_params.atr_mult)

    candidates = {
        "cash": cash_signal,
        "buy_and_hold": buy_and_hold_signal,
        trend_name: trend_fn,
        tsmom_name: make_tsmom_signal(tsmom_params),
        donchian_name: make_donchian_signal(donchian_params),
        "mean_reversion_range": make_mean_reversion_signal(),
        "ml_logistic": ml_fn,
        "combo_gate": gated_fn,
        "combo_blend": blend_fn,
        "combo_division": division_fn,
    }

    oos_rows = []
    oos_equity = {}
    test_start = pd.Timestamp(TEST_START, tz="UTC")
    for name, signal in candidates.items():
        summary = evaluate_signal(
            frame,
            signal,
            config=cfg,
            warmup=200,
            trade_start=TEST_START,
        )
        equity = summary["equity"].loc[summary["equity"].index >= test_start]
        summary["equity"] = equity
        if len(equity) > 1:
            summary["total_return"] = float(equity.iloc[-1] / equity.iloc[0] - 1)
            summary["final_equity"] = float(equity.iloc[-1])
            summary["start_equity"] = float(equity.iloc[0])
            years = max(len(equity) - 1, 1) / 365
            summary["cagr"] = float((equity.iloc[-1] / equity.iloc[0]) ** (1 / years) - 1) if equity.iloc[0] > 0 else 0.0
            peak = equity.cummax()
            summary["max_drawdown"] = float((equity / peak - 1.0).min())
            rets = equity.pct_change().fillna(0.0)
            std = float(rets.std(ddof=1) or 0.0)
            summary["sharpe"] = float(rets.mean() / std * (365 ** 0.5)) if std else 0.0
        exposure = summary.get("exposure_series")
        if exposure is not None:
            sliced_exposure = exposure.loc[exposure.index >= test_start]
            summary["exposure"] = float(sliced_exposure.mean()) if len(sliced_exposure) else 0.0
        row = format_metric_row(name, summary)
        oos_rows.append(row)
        oos_equity[name] = equity

    # Sensitivity: fees and a couple of nearby trend parameters, OOS only.
    sensitivity = []
    for fee in (0.006, 0.012, 0.020):
        fee_cfg = BacktestConfig(fee_rate=fee)
        summary = evaluate_signal(frame, trend_fn, config=fee_cfg, warmup=200, trade_start=TEST_START)
        sensitivity.append({"case": f"trend_fee_{fee}", **format_metric_row("trend", summary)})
    for atr_mult in (2.5, 3.0, 3.5):
        params = TrendParams(
            sma_fast=trend_params.sma_fast,
            sma_slow=trend_params.sma_slow,
            atr_mult=atr_mult,
        )
        summary = evaluate_signal(frame, make_trend_signal(params), config=cfg, warmup=200, trade_start=TEST_START)
        sensitivity.append({"case": f"trend_atr_{atr_mult}", **format_metric_row("trend", summary)})

    ten_pound_rows = []
    for name in ("buy_and_hold", trend_name, "ml_logistic", "combo_gate", "combo_blend", "combo_division"):
        summary = evaluate_signal(frame, candidates[name], config=ten_pound, warmup=200, trade_start=TEST_START)
        ten_pound_rows.append(format_metric_row(name, summary))

    ranked = sorted(
        [
            row
            for row in oos_rows
            if row["name"] not in {"cash", "buy_and_hold"} and row["exposure"] > 0
        ],
        key=lambda row: (row["sharpe"], row["cagr"]),
        reverse=True,
    )
    if not ranked:
        ranked = [row for row in oos_rows if row["name"] == "cash"]
    best_active = ranked[0]
    bah = next(row for row in oos_rows if row["name"] == "buy_and_hold")
    cash = next(row for row in oos_rows if row["name"] == "cash")
    beats_bah = best_active["sharpe"] > bah["sharpe"] and best_active["cagr"] > bah["cagr"]
    beats_cash = best_active["sharpe"] > cash["sharpe"] and best_active["cagr"] > cash["cagr"]
    chosen = best_active if beats_cash else cash

    CHART_DIR.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(10, 5))
    for name in ("buy_and_hold", chosen["name"], "ml_logistic", "combo_gate", "combo_blend", "combo_division"):
        series = oos_equity.get(name)
        if series is None or series.empty:
            continue
        normalised = series / series.iloc[0]
        ax.plot(normalised.index, normalised.values, label=name)
    ax.set_title(f"{product} held-out equity vs buy-and-hold (after fees)")
    ax.set_ylabel("Growth of £1")
    ax.legend()
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    chart_path = CHART_DIR / "equity_vs_buy_and_hold.png"
    fig.savefig(chart_path, dpi=120)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 4))
    names = [row["name"] for row in oos_rows]
    sharpes = [row["sharpe"] for row in oos_rows]
    ax.barh(names, sharpes)
    ax.set_title("Held-out Sharpe after fees")
    fig.tight_layout()
    sharpe_path = CHART_DIR / "oos_sharpe.png"
    fig.savefig(sharpe_path, dpi=120)
    plt.close(fig)

    payload = {
        "product": product,
        "train_end": TRAIN_END,
        "test_start": TEST_START,
        "fee_rate": cfg.fee_rate,
        "slippage_rate": cfg.slippage_rate,
        "tuned": {
            "trend": {"name": trend_name, "params": trend_params.__dict__},
            "tsmom": {"name": tsmom_name, "params": tsmom_params.__dict__},
            "donchian": {"name": donchian_name, "params": donchian_params.__dict__},
            "blend_weight_ml": blend_weight,
            "ml_threshold": ml_threshold,
        },
        "ml_model": model.to_dict(),
        "oos": oos_rows,
        "sensitivity": sensitivity,
        "ten_pound_oos": ten_pound_rows,
        "chosen": chosen,
        "best_active": best_active,
        "buy_and_hold": bah,
        "beats_buy_and_hold": beats_bah,
        "beats_cash": beats_cash,
        "charts": [str(chart_path), str(sharpe_path)],
        "bars": {"full": len(frame), "train": len(train), "test_with_warmup": len(test)},
    }
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(json.dumps(payload, indent=2, default=str))

    chosen_payload = {
        "strategy_id": chosen["name"] if chosen["name"] != "cash" else "cash",
        "product": product,
        "decision_timeframe": "1d",
        "trend_params": trend_params.__dict__,
        "ml_model": model.to_dict(),
        "blend_weight_ml": blend_weight,
        "ml_threshold": ml_threshold,
        "fee_rate": cfg.fee_rate,
        "min_confidence": 55,
        "beats_buy_and_hold": beats_bah,
        "beats_cash": beats_cash,
        "best_active": best_active,
        "oos": chosen,
        "note": (
            "No active candidate beat buy-and-hold or cash out of sample after fees. "
            "The engine therefore stands aside."
            if chosen["name"] == "cash"
            else "Chosen from held-out after-fee results."
        ),
    }
    CHOSEN_PATH.write_text(json.dumps(chosen_payload, indent=2))
    return payload


if __name__ == "__main__":
    results = run_research()
    print(json.dumps({
        "chosen": results["chosen"],
        "best_active": results["best_active"],
        "oos": results["oos"],
        "beats_buy_and_hold": results["beats_buy_and_hold"],
        "beats_cash": results["beats_cash"],
    }, indent=2))
