import assert from "node:assert/strict";
import test from "node:test";
import {
  chartHistory,
  finiteNumber,
  formatGBP,
  formatPercent,
  normalizeHistory,
  paperTradeMessage,
  validatePortfolio,
  type PortfolioSummary,
} from "./portfolio";

const summary: PortfolioSummary = {
  user_id: "alice",
  as_of: "2026-01-02T10:00:00Z",
  starting_balance_gbp: 5000,
  cash: 4900,
  invested: 100,
  market_value: 110,
  portfolio_value: 5010,
  total_pnl: 10,
  return_percent: 0.2,
  trade_count: 1,
  open_positions: [],
};

test("GBP and percentages distinguish absent data from genuine zero and losses", () => {
  for (const missing of [null, undefined, "", " ", NaN, Infinity, {}, false]) {
    assert.equal(finiteNumber(missing), null);
    assert.equal(formatGBP(missing), "—");
    assert.equal(formatPercent(missing), "—");
  }
  assert.equal(formatGBP(0), "£0.00");
  assert.equal(formatGBP("10000.5"), "£10,000.50");
  assert.equal(formatGBP(-1250.5, true), "-£1,250.50");
  assert.equal(formatGBP(10, true), "+£10.00");
  assert.equal(formatGBP(-0), "£0.00");
  assert.equal(formatPercent(-100), "-100.00%");
});

test("summary validates server totals and configured starting balance, never substitutes recent trades", () => {
  assert.equal(validatePortfolio(summary, "alice"), summary);
  assert.throws(
    () => validatePortfolio({} as PortfolioSummary, "alice"),
    /invalid/,
  );
  assert.throws(() => validatePortfolio(summary, "bob"), /invalid/);
  assert.throws(
    () => validatePortfolio({ ...summary, portfolio_value: 0 }, "alice"),
    /inconsistent/,
  );
  assert.throws(
    () => validatePortfolio({ ...summary, total_pnl: NaN }, "alice"),
    /invalid/,
  );
  assert.throws(
    () => validatePortfolio({ ...summary, return_percent: 99 }, "alice"),
    /inconsistent/,
  );
});

test("history sorts instants, deduplicates timestamps and rejects invalid or foreign rows", () => {
  const rows = [
    {
      user_id: "alice",
      portfolio_value: "5010",
      created_at: "2026-01-02T10:00:00Z",
    },
    {
      user_id: "alice",
      portfolio_value: 5000,
      created_at: "2026-01-01T12:00:00+02:00",
    },
  ];
  const points = normalizeHistory([...rows, rows[0]], "alice");
  assert.deepEqual(
    points.map((point) => point.portfolio_value),
    [5000, 5010],
  );
  assert.equal(points[0].created_at, "2026-01-01T10:00:00.000Z");
  for (const invalid of [
    { ...rows[0], user_id: "bob" },
    { ...rows[0], portfolio_value: null },
    { ...rows[0], created_at: "bad" },
  ]) {
    assert.throws(() => normalizeHistory([invalid], "alice"));
  }
});

test("charts share actual snapshots and the current valuation, with no invented baseline or future point", () => {
  assert.deepEqual(chartHistory([], null), []);
  assert.equal(chartHistory([], summary).length, 1);
  const point = { portfolio_value: 5010, created_at: summary.as_of };
  assert.deepEqual(chartHistory([point], summary), [point]);
  const newer = { ...point, created_at: "2026-01-03T00:00:00Z" };
  assert.deepEqual(chartHistory([newer], summary), [newer]);
});

test("paper trade messages describe HOLD, blocked BUY, observed SELL and saved BUY accurately", () => {
  assert.match(
    paperTradeMessage({
      executed: false,
      decision: { action: "HOLD" },
      reason: "Signal uncertain.",
    }),
    /HOLD: Signal uncertain/,
  );
  assert.match(
    paperTradeMessage({
      executed: false,
      decision: { action: "BUY" },
      reason: "Daily loss limit reached.",
    }),
    /BUY: Daily loss/,
  );
  assert.match(
    paperTradeMessage({
      executed: false,
      decision: { action: "SELL" },
      reason: "Paper SELL execution is not enabled.",
    }),
    /SELL: Paper SELL execution/,
  );
  assert.match(
    paperTradeMessage({
      executed: true,
      trade: { side: "buy", symbol: "BTC-GBP", value_gbp: 100 },
      warnings: ["Snapshot unavailable."],
    }),
    /Paper BUY executed for BTC-GBP \(£100.00\).*Warning/,
  );
  assert.throws(() => paperTradeMessage({} as never), /invalid/);
});
