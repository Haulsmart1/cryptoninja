# Strategy v2: honest after-fee research

Paper mode remains the default. This candidate does not place live orders.
Training is offline. The engine only loads a small JSON file.

## What changed

The old engine used one hourly SMA20, hard-coded confidence of 88/54, a £10,000
sizing balance, and never sold. Strategy v2 adds:

- Public Coinbase candle download and cache for BTC-GBP, ETH-GBP and SOL-GBP
- An event-driven backtester with next-bar fills, 1.2% taker fees, slippage,
  a £0.72 minimum order, and a cash/position ledger
- Rule-based candidates, a logistic forecast model, and three ML/trend combinations
- Walk-forward tuning on data before 2024-01-01 and a held-out test after that date
- Position-aware paper decisions, sells, stops, persisted emergency stop, and a
  daily-loss counter
- A Coinbase Advanced Trade adapter that stays disabled unless
  `LIVE_TRADING_ENABLED=true` and the key env vars are present

## Method

- Data: Coinbase Exchange public candles, daily decisions
- Train/tune: BTC-GBP through 2023-12-31
- Test: 2024-01-01 to 2027-01-01, starting from cash
- Costs: 1.2% fee each side plus 5 bp slippage
- Long-only spot, no leverage
- ML: L2 logistic regression on multi-horizon returns, volatility, trend distance,
  ATR, volume and RSI; labels purged by the forecast horizon; Platt calibration
- Combinations:
  - **Gate:** forecast proposes, trend/regime must confirm
  - **Blend:** weighted score, weight fitted on the training fold only
  - **Division of labour:** forecast sets entry and size; ATR trail, momentum
    break and regime filter own the exits

Parameters were chosen only on the training window.

## Held-out BTC-GBP results after fees

Starting equity £10,000. Cash is the no-trade baseline.

| Strategy | CAGR | Max DD | Sharpe | Sortino | Trades | Fees £ | Win rate | Exposure | Total return |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cash | 0.0% | 0.0% | 0.00 | 0.00 | 0 | 0 | 0% | 0% | 0.0% |
| Buy and hold | 3.4% | -63.9% | 0.31 | 0.12 | 1 | 119 | n/a | 99.9% | +10.6% |
| Trend 20/100 + ATR 3.5 | -24.6% | -65.5% | -0.64 | -0.16 | 34 | 5,947 | 18% | 47% | -57.1% |
| TSMOM 60d | -29.5% | -71.9% | -0.89 | -0.21 | 44 | 6,489 | 25% | 42% | -65.0% |
| Donchian 20/10 | -10.9% | -45.2% | -0.30 | -0.05 | 19 | 3,744 | 47% | 25% | -29.3% |
| Range mean reversion | -2.2% | -7.2% | -0.74 | -0.03 | 7 | 567 | 43% | 0.7% | -6.5% |
| ML logistic | -2.7% | -19.3% | -0.25 | -0.09 | 380 | 880 | 76% | 69% | -7.8% |
| Combo gate | -2.7% | -13.1% | -0.29 | -0.06 | 235 | 1,228 | 72% | 38% | -7.8% |
| Combo blend | -7.8% | -26.8% | -1.02 | -0.32 | 534 | 2,306 | 57% | 90% | -21.7% |
| Combo division | -2.8% | -14.0% | -0.31 | -0.06 | 211 | 1,462 | 75% | 36% | -8.0% |

![Held-out equity versus buy-and-hold](strategy-v2/equity_vs_buy_and_hold.png)

![Held-out Sharpe after fees](strategy-v2/oos_sharpe.png)

## Combinations

None of the three combinations beat the standalone logistic model, cash, or
buy-and-hold out of sample after fees. The blend weight fitted on the training
fold collapsed to 1.0 on the forecast, then still lost money on the hold-out.
Gating and division of labour reduced exposure versus raw ML, but fees and
whipsaw still left them behind cash.

## Sensitivity

The tuned trend rule stayed negative after fees at 0.6%, 1.2% and 2.0% per side.
Nearby ATR multiples of 2.5, 3.0 and 3.5 also lost money. Lower fees reduced the
damage; they did not create an edge.

On a £10 account the same ranking holds. Buy-and-hold finished near £11.06.
The best active model finished near £9.49. Minimum order size and 1.2% fees
make a £10 live pilot a poor experiment.

## Chosen policy

**Stand aside in cash.**

Buy-and-hold won the held-out window. Every active candidate, including the
logistic model and all three combinations, lost to both buy-and-hold and cash
after fees. The engine therefore loads `strategy_id: cash` and returns HOLD.
That is a deliberate result, not a missing model.

## Running cost

| Item | Cost |
| --- | --- |
| Existing DigitalOcean engine | about $5/month, already paid |
| Coinbase public candles | £0 |
| Paid data feeds | £0 |
| LLM calls in the trading loop | £0 |
| Offline training | local or CI only |
| Incremental running cost of strategy v2 | about £0 |

The live loop only needs public candles and a JSON parameter file, which fits
the 0.5 GB droplet. No LightGBM or sklearn runtime is required.

## Live-trading safety, still disabled

The adapter can preview, then submit limit IOC orders on BTC-GBP, ETH-GBP and
SOL-GBP. It refuses to start unless live trading is explicitly enabled, the
CDP key is present, the persisted kill switch is off, and
`GET /key_permissions` shows view+trade with transfer disabled. Order intents
are idempotent. Caps default to £10 per order and £10 total exposure.
Unit tests mock Coinbase. This branch does not send a real order.

## Verdict

Do not run the active models with real money. After 1.2% Coinbase taker fees,
nothing beat buy-and-hold out of sample, and nothing beat cash either.
A £10 live pilot would mostly buy fees and noise. Keep paper mode on, leave
the kill switch stopped, and treat buy-and-hold as the benchmark to beat
before any later live trial.

## Reproduce

```bash
cd services/trading-engine
python scripts/../../scripts/download_candles.py
python -m research.run
python -m unittest discover -s tests
```

Cached candles stay in `services/trading-engine/data/cache/` and are gitignored.
A small BTC-GBP daily fixture is committed for tests.
