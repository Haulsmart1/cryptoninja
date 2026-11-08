# Dashboard repair and release guide

These fixes were prepared and validated locally on 7 November 2026. The owner
authorized publication to main and production on 8 November. The original local
validation made no deployment, credential rotation, schema change or production
data write. Release verification is a separate step.

## Behavior and root causes

| Problem | Root cause | Repair |
| --- | --- | --- |
| £0 / −100% on initial load | Health completed a shared loading flag; client fallback reconstructed equity from the last ten trades and a hard-coded £10,000 | Authoritative full-ledger engine summary supplies all totals, positions, starting balance and valuation time. Missing values stay unavailable; genuine zero stays zero. |
| Incorrect holdings and sale P&L | Recent rows were used as a ledger and sale proceeds were subtracted from cost basis | Engine replays all filled trades chronologically using weighted average cost; unfilled rows are excluded and invalid filled ledgers fail explicitly. |
| Wrong or stale charts | Independent polling of the oldest 100 rows, plus invented fallback/future points | A shared source reads the latest 100 owner snapshots, sorts actual instants, and appends only a real current valuation. Both charts use the same points, linear interpolation and a time axis. One point stays one point. |
| Cross-user exposure risk | Old anonymous portfolio-live route, unscoped reusable loader, reliance on RLS alone in widgets | All private proxies require Bearer auth; FastAPI verifies it with Supabase. Ledger reads use the verified user's JWT and owner filter. Browser reads and realtime subscriptions also filter ownership. Previous-user state is cleared. RLS is not weakened. |
| Silent failed trades | `log_paper_trade` ignored failed HTTP writes; auxiliary logging preceded the ledger commit | A filled trade is reported only after Supabase acknowledges its owner and engine trade ID. Subsequent journal/snapshot failures produce warnings while preserving the confirmed execution result. |
| Misleading HOLD/SELL | All actions other than BUY returned an execution-not-enabled message | HOLD explains the no-trade decision; SELL is explicitly an observed signal with execution disabled; BUY reports the persisted fill or the applicable block. SELL execution remains disabled. |
| False analysis | Every product used BTC candles; provider failures became plausible HOLD responses | Candle requests use the requested GBP product, validate the response, and surface unavailable/incomplete data. Missing held-asset quotes never become zero or cost-basis valuations. |
| Risk and stop races | Shared in-memory daily loss was never populated; blocking market calls delayed stop handling; cancellation could abandon an in-flight write | Daily realised loss is replayed per owner in UTC, owner locks serialize execution/read state, blocking calls leave the event loop, and stop waits for settling writes. Emergency stop is rechecked immediately before submission. |
| Small cash overspend | Display cash was rounded before sizing | Execution uses precise available ledger cash, floors quantity to 8 decimals and checks the final value against cash and the trade cap. |
| Wrong engine at startup | README used an old unauthenticated skeleton entrypoint | `main:app` is canonical; `app.main:app` aliases the same authenticated application. The old arbitrary `/paper/order` route is removed. |
| Encoding and inconsistent API errors | Dashboard mojibake, UTF-16 requirements, BOM-prefixed launch files, duplicated proxy logic | Shared en-GB GBP formatting, UTF-8 source/dependency/launch files, and a single proxy with timeouts, no-store caching, JSON checks and preserved error statuses. |

Health reports process/configuration readiness, not proof of a working database.
The dashboard identifies a successful portfolio read separately. GETs do not
write snapshots. Manual and automated decisions save actual snapshots, including
HOLD/observed SELL cycles. Recent trades are a journal, never the balance source.
Snapshot and AI-memory failures remain visible; no finance is synthesized to fill
a gap. Fixed watchlist examples remain explicitly labelled illustrative.

## Files changed

- Dashboard and data flow: `apps/web/app/dashboard/page.tsx`,
  `apps/web/app/trades/page.tsx`, `apps/web/lib/{portfolio,api,engine-proxy,use-dashboard-data}.ts`,
  `apps/web/lib/{auth-fetch,trading-engine}.ts`.
- Dashboard components: `PortfolioChart`, `EquityCurve`, `MarketIntelligence`,
  `AutoTraderPanel`, `AISignalFeed`, `AIReasoningPanel` under `apps/web/components`.
- Next proxy handlers: portfolio, portfolio-live, trading health/run-paper/analysis,
  market BTC/prices, and all auto-trader handlers under `apps/web/app/api`.
- Engine: `main.py`, `app/main.py`, `auth.py`, `portfolio.py`, `portfolio_service.py`,
  `paper_broker.py`, `risk_engine.py`, `decision/engine.py`, `analysis.py`,
  `market_data.py`, `auto_trader.py`, `supabase_client.py`, `config.py`.
- Tests: frontend portfolio/API unit tests; Playwright config, dashboard suite and
  loopback integration harness; Python API/ledger/market-decision regressions and
  expanded auto-trader safety tests.
- Setup/CI: README, this guide, SETUP, environment examples, web package/lockfile,
  engine requirements/Procfile/Dockerfile, `.gitignore`, and GitHub Actions CI.
  The decision engine also sizes against the configured starting balance instead
  of assuming £10,000.

No Supabase migrations or auth callback/login/recovery behavior was changed.
Next.js remains the repository's existing **15.5.28**, not the older README's 14.

## Verification results (7 November 2026)

| Check | Result |
| --- | --- |
| `npm test` | 18 passed, including the existing 5 auth cases |
| `npm run lint` | Passed |
| `npm run build` | Passed with inert loopback public Supabase build settings |
| `PLAYWRIGHT_USE_PRODUCTION=1 npm run test:e2e` | 7 passed against the optimized production server |
| Python compilation of the full engine | Passed |
| `python -m unittest discover -s tests -v` | 39 passed |
| `python -m pip check` | No broken requirements |
| `git diff --check` and changed-file UTF-8 scan | Passed |

The browser suite verifies real button requests through Next and FastAPI into
isolated fixture storage, including saved fills and rendered equity/chart updates.
A read-only production schema check on 8 November confirmed the required columns,
enabled RLS, authenticated SELECT grants, and per-owner SELECT policies on all four
trading tables. Authenticated user journeys and the new deployment still require
release verification. One initial clean build emitted the existing
Supabase SDK Edge metadata warning; the build succeeded and the production-server
browser tests exercised middleware/session behavior successfully.

## Local validation

```bash
cd apps/web
npm ci
npm test
npm run lint
npm run build
npx playwright install chromium
npm run test:e2e
# To exercise the optimized build (built with the loopback public test config):
PLAYWRIGHT_USE_PRODUCTION=1 npm run test:e2e
```

The browser suite starts the **real Next frontend and API proxies, real FastAPI
engine, and an in-memory Supabase HTTP fixture on loopback**. Test sessions,
quotes, historical rows and decisions are explicitly isolated fixtures, never
fallback app data. It overrides connection variables, uses ports 3000, 4100 and
8001, and requires the Python virtual environment below. It does not connect to
hosted Supabase, Coinbase or production. Do not run the fixture server as a
production service. Use Python 3.12 and Node 20 or newer.

```bash
cd services/trading-engine
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m compileall -q -x '/\.venv/' .
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m pip check
```

The focused tests cover initial/failed portfolio loading, real zero formatting,
GBP/UTF-8, cost basis and realised/unrealised P&L, full-ledger pagination,
owner isolation, timestamps, bad/missing quotes, proxy auth/error/timeout behavior,
durable and failed writes, HOLD/BUY/SELL, cash precision, risk limits, stop safety,
authenticated controls and rendered charts.

## Deployment procedure — requires owner approval

1. Review the local diff and validation report. Supply the intended hosting
   environment through its secret settings; do not paste keys into code or chat.
   Web: `NEXT_PUBLIC_SUPABASE_URL`, public `NEXT_PUBLIC_SUPABASE_ANON_KEY`, and
   server-only `TRADING_ENGINE_URL`. Engine: `SUPABASE_URL`, server-only
   `SUPABASE_SERVICE_KEY`, `PAPER_TRADING=true`, and the existing starting balance,
   max trade and daily-loss settings. Preserve the existing starting balance for
   existing ledgers: changing it changes historical equity/P&L.
2. Inspect the existing target database read-only before any migration. Required
   tables are `paper_trade_logs`, `portfolio_history`, `ai_signals`, `ai_memories`;
   each needs ownership and the fields declared in migrations 002–006. Confirm
   migration 005's per-owner authenticated SELECT policies and enabled RLS, and
   006's per-owner memory policy. Legacy public SELECT policies must be absent.
   Confirm normal authenticated SELECT grants. User reads must execute under
   their JWT, not the service role. Existing server-only write credentials remain
   used only for records attributed to a verified owner.
3. **Do not replay the historical migration folder blindly.** It contains two
   overlapping initial schemas (0001 and 001), non-idempotent policy definitions,
   and potentially different existing profile shapes. Reconcile actual schema
   and migration history first. Any required schema repair or application of
   missing 005/006 needs separate approval. Unassigned legacy rows are deliberately
   not attributed to a guessed user.
4. After approval, release the backend first with build command
   `pip install -r requirements.txt`, working directory `services/trading-engine`,
   and start command `uvicorn main:app --host 0.0.0.0 --port "$PORT" --workers 1`.
   Keep exactly **one process and one instance**. The existing Dockerfile and
   Procfile also select `main:app`. Wait for `/health` readiness.
5. Configure the web project's root as `apps/web`, install with `npm ci`, build
   with `npm run build`, then start with `npm start` (or the existing Next hosting
   adapter). Public Supabase variables must be set at build time. No service key
   may have a `NEXT_PUBLIC_` name. No localhost engine fallback is used in hosted
   proxies. Configure the host's POST duration to allow the proxy's 60s timeout.
6. Verify an intended-origin Supabase login/callback and expired-session error;
   unauthenticated portfolio/trade/control requests must be 401. Check portfolios
   and history under two authorized test accounts. Confirm GBP values, matching
   charts and user-scoped history. Use an approved non-production paper account
   for an explicit Run Paper Trade/start/stop/emergency/reset smoke test. A real
   HOLD remains a valid successful evaluation; do not force a BUY for validation.

## Remaining operational limits and blockers

- Production metadata was checked read-only on 8 November: the required schema,
  authenticated SELECT grants and owner RLS policies exist, and the existing
  engine health is healthy with paper trading enabled. No production rows or
  credentials were changed. Authenticated user journeys and release-specific
  runtime health still need verification against the deployed version.
- Auto-trader tasks, verified token cache, locks, counters and emergency flags are
  process-local. A restart stops automation; it does not automatically resume it.
  Safety-lock state is not durable. Scaling or multiple workers requires database
  transactional execution/locking and persistent control state first. Never scale
  this implementation beyond the documented single worker/instance.
- Background reads use the most recently verified user token. An open authenticated
  dashboard refreshes it via normal requests; if the session expires without refresh,
  RLS denies ledger reads and execution fails closed. Status reports cycle failures.
- A database timeout can leave write outcome uncertain; the API says to refresh
  history before retrying and never automatically retries a paper order. Ancillary
  records are not in the same transaction as the trade; failures produce explicit
  warnings and can leave snapshot/journal gaps. Cross-worker exactly-once execution
  is outside this release's supported topology. Automation stops when a trade
  write cannot be confirmed, pending manual reconciliation and restart.
- SELL execution is intentionally still disabled. Stop-loss/take-profit values are
  decision metadata, not newly enabled order automation. No live-money path exists.

## Exact changed-file inventory

- `.github/workflows/ci.yml`
- `.gitignore`
- `README.md`
- `apps/web/.env.example`
- `apps/web/app/api/autotrader/emergency-stop/route.ts`
- `apps/web/app/api/autotrader/reset-emergency-stop/route.ts`
- `apps/web/app/api/autotrader/start/route.ts`
- `apps/web/app/api/autotrader/status/route.ts`
- `apps/web/app/api/autotrader/stop/route.ts`
- `apps/web/app/api/market/btc/route.ts`
- `apps/web/app/api/market/prices/route.ts`
- `apps/web/app/api/portfolio-live/route.ts`
- `apps/web/app/api/portfolio/route.ts`
- `apps/web/app/api/trading/analysis/[symbol]/route.ts`
- `apps/web/app/api/trading/analysis/route.ts`
- `apps/web/app/api/trading/health/route.ts`
- `apps/web/app/api/trading/run-paper/route.ts`
- `apps/web/app/dashboard/page.tsx`
- `apps/web/app/trades/page.tsx`
- `apps/web/components/AIReasoningPanel.tsx`
- `apps/web/components/AISignalFeed.tsx`
- `apps/web/components/AutoTraderPanel.tsx`
- `apps/web/components/EquityCurve.tsx`
- `apps/web/components/MarketIntelligence.tsx`
- `apps/web/components/PortfolioChart.tsx`
- `apps/web/lib/api.ts`
- `apps/web/lib/auth-fetch.ts`
- `apps/web/lib/engine-proxy.test.ts`
- `apps/web/lib/engine-proxy.ts`
- `apps/web/lib/market-prices.test.ts`
- `apps/web/lib/portfolio.test.ts`
- `apps/web/lib/portfolio.ts`
- `apps/web/lib/trading-engine.ts`
- `apps/web/lib/use-dashboard-data.ts`
- `apps/web/package-lock.json`
- `apps/web/package.json`
- `apps/web/playwright.config.ts`
- `apps/web/tests/dashboard.spec.ts`
- `apps/web/tests/serve_test_stack.py`
- `docs/SETUP.md`
- `docs/dashboard-repair.md`
- `services/trading-engine/.env.example`
- `services/trading-engine/Dockerfile`
- `services/trading-engine/Procfile`
- `services/trading-engine/analysis.py`
- `services/trading-engine/app/main.py`
- `services/trading-engine/auth.py`
- `services/trading-engine/auto_trader.py`
- `services/trading-engine/config.py`
- `services/trading-engine/decision/engine.py`
- `services/trading-engine/main.py`
- `services/trading-engine/market_data.py`
- `services/trading-engine/paper_broker.py`
- `services/trading-engine/portfolio.py`
- `services/trading-engine/portfolio_service.py`
- `services/trading-engine/requirements.txt`
- `services/trading-engine/risk_engine.py`
- `services/trading-engine/supabase_client.py`
- `services/trading-engine/tests/test_api.py`
- `services/trading-engine/tests/test_auto_trader_safety.py`
- `services/trading-engine/tests/test_market_decisions.py`
- `services/trading-engine/tests/test_portfolio_regressions.py`
