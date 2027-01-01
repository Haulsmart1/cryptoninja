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

## Slow long-only uptrend follow-up

Coinbase spot cannot profit from a decline, so this follow-up tests slow
uptrend rules that stay long only while the rise is intact and otherwise sit
in cash. Parameters were chosen only on data before 2024-01-01. The hold-out
is still 2024-01-01 to 2027-01-01, starting from cash, with no look-ahead.
Turnover is penalised on the training folds. The tuned rules trade about
4 to 5 times a year.

Candidates:

- Multi-timeframe regime: daily close above the slow SMA, daily SMA50 above
  that SMA, and the last completed weekly close above its 40-week SMA
- Donchian breakout with a chandelier ATR trail
- The same regime, with the logistic model allowed only as an entry gate
- Volatility targeting was in the training grid; full exposure won on the
  training folds

### Fee source

The original brief used 1.2% taker and 0.6% maker. Those are no longer the
lowest-tier Coinbase Advanced rates. Coinbase's 16 September 2026 fee note
says the UK/EU entry tier is **0.25% maker and 0.50% taker**:
https://www.coinbase.com/blog/were-lowering-fees-for-many-active-traders-on-coinbase-advanced

The tables below keep 1.2% taker as a conservative stress case, then use the
current UK 0.50% taker and 0.25% maker rates. Slippage is 5 bp on taker fills.
Maker fills are post-only: the order is rejected if the next open would take,
fills only if price later trades through the limit, and is cancelled after two
missed bars. Protective stops still pay the taker fee.

### Hold-out, £10,000, 1.2% taker stress case

| Strategy | Total return | Sharpe | Max DD | Trades/year | Fees £ |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cash | 0.0% | 0.00 | 0.0% | 0.00 | 0 |
| Buy and hold | +10.6% | 0.31 | -63.9% | 0.33 | 119 |
| MTF regime 100/4.5 ATR | -19.9% | -0.06 | -35.5% | 5.00 | 3,264 |
| Chandelier 40 / 4.0 ATR | -28.7% | -0.22 | -47.6% | 4.00 | 2,316 |
| ML-gated regime | -11.5% | 0.03 | -35.8% | 3.66 | 2,490 |

### Hold-out, £10,000, current UK 0.50% taker

| Strategy | Total return | Sharpe | Max DD | Trades/year | Fees £ |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cash | 0.0% | 0.00 | 0.0% | 0.00 | 0 |
| Buy and hold | +11.4% | 0.31 | -63.9% | 0.33 | 50 |
| MTF regime 100/4.5 ATR | -1.1% | 0.15 | -29.2% | 5.00 | 1,512 |
| Chandelier 40 / 4.0 ATR | -15.7% | -0.04 | -40.1% | 4.00 | 1,045 |
| ML-gated regime | +3.2% | 0.19 | -29.2% | 3.66 | 1,121 |

### Hold-out, £10,000, current UK 0.25% maker with missed fills

| Strategy | Total return | Sharpe | Max DD | Trades/year | Fees £ |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cash | 0.0% | 0.00 | 0.0% | 0.00 | 0 |
| Buy and hold | +11.7% | 0.31 | -63.9% | 0.33 | 25 |
| MTF regime 100/4.5 ATR | +5.7% | 0.22 | -35.9% | 4.66 | 1,006 |
| Chandelier 40 / 4.0 ATR | -21.2% | -0.12 | -42.0% | 4.00 | 761 |
| ML-gated regime | -7.1% | 0.07 | -37.5% | 3.66 | 736 |

![Uptrend hold-out equity versus buy-and-hold](strategy-v2/uptrend_equity_vs_buy_and_hold.png)

### £10 account

| Fee case | Cash | Buy and hold | Best active | Best active end £ |
| --- | ---: | ---: | --- | ---: |
| 1.2% taker | £10.00 | £11.06 | ML-gated regime -11.5% | 8.85 |
| UK 0.50% taker | £10.00 | £11.14 | ML-gated regime +3.2% | 10.32 |
| UK 0.25% maker | £10.00 | £11.17 | MTF regime +5.7% | 10.57 |

### Uptrend verdict

At the old 1.2% taker rate, no uptrend candidate beat cash.

At the current UK 0.50% taker rate, the ML-gated regime beat cash by 3.2%,
with a smaller drawdown than buy-and-hold. It did not beat buy-and-hold on
return or on Sharpe.

On the maker path, the ungated MTF regime beat cash by 5.7%. The ML gate did
not. Neither beat buy-and-hold on return or Sharpe. Missed post-only fills
changed the ranking, so the maker result is not a free lunch.

The cash edge is small, fee-sensitive, and absent in the 1.2% stress case.
The paper engine therefore stays in cash. Do not run these rules with real
money. Buy-and-hold still won the hold-out, at the cost of a 64% drawdown.

The disabled adapter now also supports post-only `limit_limit_gtc` orders.
Tests mock that path. No live order is sent.

## Verdict

Do not run the active models with real money. After realistic Coinbase fees,
nothing beat buy-and-hold out of sample. A slow uptrend rule can edge cash
only in some current UK fee cases, and that edge disappears at 1.2% taker.
A £10 live pilot is still a poor experiment. Keep paper mode on and leave
the kill switch stopped.

## Reproduce

```bash
cd services/trading-engine
python scripts/../../scripts/download_candles.py
python -m research.run
python -m research.run_uptrend
python -m unittest discover -s tests
```

Cached candles stay in `services/trading-engine/data/cache/` and are gitignored.
A small BTC-GBP daily fixture is committed for tests.
