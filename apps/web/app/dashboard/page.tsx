"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import AICommandCenter from "../../components/AICommandCenter";
import MarketIntelligence from "../../components/MarketIntelligence";
import AIWatchlist from "../../components/AIWatchlist";
import AutoTraderPanel from "../../components/AutoTraderPanel";
import AIReasoningPanel from "../../components/AIReasoningPanel";
import AISignalFeed from "../../components/AISignalFeed";
import PortfolioChart from "../../components/PortfolioChart";
import EquityCurve from "../../components/EquityCurve";
import { authFetch } from "../../lib/auth-fetch";
import { readJson } from "../../lib/api";
import {
  formatGBP,
  formatPercent,
  paperTradeMessage,
  type PaperResult,
  type PaperTrade,
} from "../../lib/portfolio";
import { useDashboardData } from "../../lib/use-dashboard-data";

export default function DashboardPage() {
  const account = useDashboardData();
  const { portfolio, health, userId, refresh } = account;
  const [runningTrade, setRunningTrade] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [message, setMessage] = useState("");
  const [actionError, setActionError] = useState("");
  const [selectedTrade, setSelectedTrade] = useState<PaperTrade | null>(null);
  const [controlsVersion, setControlsVersion] = useState(0);
  const [safetyLocked, setSafetyLocked] = useState(false);
  const busy = useRef(false);
  const owner = useRef(userId);
  owner.current = userId;
  useEffect(() => {
    setSelectedTrade(null);
    setMessage("");
    setActionError("");
    setSafetyLocked(false);
  }, [userId]);

  const online = health?.status === "healthy";
  const paperReady = online && health?.paper_trading === true;
  const holdings = portfolio?.open_positions ?? [];
  const unavailable =
    account.loading && !account.authError ? "Loading..." : "—";
  const money = (value: unknown, signed = false) =>
    value == null ? unavailable : formatGBP(value, signed);
  const history = {
    data: account.points,
    loading: (account.loading || account.historyLoading) && !account.authError,
    refreshing: account.refreshing,
    error: account.authError ?? account.historyError ?? account.portfolioError,
    onRefresh: refresh,
  };

  async function runPaperTrade() {
    if (busy.current || !userId) return;
    const actionOwner = userId;
    busy.current = true;
    setRunningTrade(true);
    setMessage("Evaluating paper-trade signal...");
    setActionError("");
    try {
      const data = await readJson<PaperResult>(
        await authFetch("/api/trading/run-paper", {
          method: "POST",
          cache: "no-store",
        }),
      );
      if (owner.current !== actionOwner) return;
      setMessage(paperTradeMessage(data));
      await refresh();
      setControlsVersion((value) => value + 1);
    } catch (error) {
      if (owner.current === actionOwner) {
        setMessage("");
        setActionError(
          error instanceof Error ? error.message : "Paper trade failed.",
        );
        void refresh();
      }
    } finally {
      busy.current = false;
      setRunningTrade(false);
    }
  }

  async function emergencyStop() {
    const actionOwner = userId;
    setStopping(true);
    setActionError("");
    try {
      const data = await readJson<{ message: string }>(
        await authFetch("/api/autotrader/emergency-stop", { method: "POST" }),
      );
      if (owner.current !== actionOwner) return;
      setSafetyLocked(true);
      setMessage(data.message);
      setControlsVersion((value) => value + 1);
    } catch (error) {
      setActionError(
        error instanceof Error ? error.message : "Emergency stop failed.",
      );
    } finally {
      setStopping(false);
    }
  }

  return (
    <main className="min-h-screen bg-[#020617] text-white">
      <div className="mx-auto max-w-7xl space-y-8 px-6 py-8">
        <nav className="flex flex-wrap items-center justify-between gap-3">
          <Link href="/" className="text-2xl font-black">
            CryptoNinja <span className="text-cyan-300">AI</span>
          </Link>
          <div className="flex gap-3">
            <Link
              href="/account"
              className="rounded-xl border border-white/10 px-5 py-3 text-sm font-bold"
            >
              Account
            </Link>
            <button
              type="button"
              onClick={() => void emergencyStop()}
              disabled={!userId || stopping}
              className="rounded-xl border border-red-400/30 bg-red-400/10 px-5 py-3 text-sm font-black text-red-300 disabled:opacity-50"
            >
              {stopping ? "Stopping..." : "Emergency Stop"}
            </button>
          </div>
        </nav>
        <section>
          <p className="text-sm font-bold tracking-[0.35em] text-cyan-300">
            COMMAND CENTER
          </p>
          <div className="mt-4 flex flex-wrap items-end justify-between gap-4">
            <div>
              <h1 className="text-5xl font-black">CryptoNinja AI Dashboard</h1>
              <p className="mt-3 text-slate-400">
                Paper trades, portfolio history, risk controls and bot activity.
              </p>
            </div>
            <p
              role="status"
              className={online ? "text-emerald-300" : "text-slate-300"}
            >
              {online
                ? "● Engine Online"
                : account.healthError
                  ? "● Engine Offline"
                  : "Checking engine..."}
            </p>
          </div>
          {account.healthError && (
            <p role="alert" className="mt-3 text-red-300">
              {account.healthError}
            </p>
          )}
          {account.authError && (
            <p role="alert" className="mt-3 text-red-300">
              {account.authError}{" "}
              <Link href="/login" className="underline">
                Sign in
              </Link>
            </p>
          )}
          {account.portfolioError && (
            <p role="alert" className="mt-3 text-red-300">
              Portfolio unavailable: {account.portfolioError}
              {portfolio ? " Showing the last successful valuation." : ""}
            </p>
          )}
          {online && !health?.paper_trading && (
            <p role="alert" className="mt-3 text-red-300">
              Paper trading is disabled. Execution is locked.
            </p>
          )}
        </section>
        <MarketIntelligence portfolio={portfolio} health={health} />
        <AICommandCenter online={online} />
        <AIReasoningPanel />
        <AIWatchlist />
        <AutoTraderPanel
          key={`autotrader:${userId ?? "signed-out"}`}
          userId={userId}
          paperReady={paperReady}
          refreshKey={controlsVersion}
          onSafetyChange={setSafetyLocked}
          onChange={refresh}
        />
        <AISignalFeed
          key={`signals:${userId ?? "signed-out"}`}
          userId={userId}
          refreshKey={controlsVersion}
        />
        <section
          className="grid gap-4 md:grid-cols-4"
          aria-label="Portfolio summary"
        >
          <Card
            label="Portfolio Value"
            value={money(portfolio?.portfolio_value)}
          />
          <Card label="Cash" value={money(portfolio?.cash)} />
          <Card label="Invested" value={money(portfolio?.invested)} />
          <Card label="Total P&L" value={money(portfolio?.total_pnl, true)} />
        </section>
        {portfolio && (
          <p className="text-xs text-slate-400">
            Valued at{" "}
            {new Date(portfolio.as_of).toLocaleString("en-GB", {
              timeZone: "UTC",
            })}{" "}
            UTC · {portfolio.trade_count} filled trades
          </p>
        )}
        <PortfolioChart {...history} />
        <EquityCurve {...history} />
        <section className="grid gap-6 lg:grid-cols-3">
          <div className="rounded-3xl border border-white/10 bg-white/[0.04] p-6 lg:col-span-2">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-2xl font-black">Trading Engine</h2>
              <button
                type="button"
                onClick={() => void runPaperTrade()}
                disabled={
                  runningTrade ||
                  !paperReady ||
                  !userId ||
                  !portfolio ||
                  !!account.portfolioError ||
                  safetyLocked
                }
                className="rounded-xl bg-cyan-300 px-5 py-3 font-black text-slate-950 disabled:opacity-50"
              >
                {runningTrade ? "Running..." : "Run Paper Trade"}
              </button>
            </div>
            <p className="mt-3 text-sm text-slate-400">
              Evaluates the current signal. HOLD and blocked decisions do not
              execute a trade.
            </p>
            {message && (
              <p
                role="status"
                className="mt-4 rounded-xl border border-white/10 p-4 text-sm text-slate-300"
              >
                {message}
              </p>
            )}
            {actionError && (
              <p role="alert" className="mt-4 text-red-300">
                {actionError}
              </p>
            )}
            <div className="mt-6 overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr>
                    <th className="p-4">System</th>
                    <th className="p-4">Status</th>
                    <th className="p-4">Details</th>
                  </tr>
                </thead>
                <tbody>
                  <Row
                    name="Trading Engine"
                    status={online ? "Online" : "Unavailable"}
                    detail="FastAPI service"
                  />
                  <Row
                    name="Paper Broker"
                    status={paperReady ? "Paper only" : "Unavailable"}
                    detail="Simulated execution"
                  />
                  <Row
                    name="Risk Engine"
                    status={
                      health?.max_trade_size_gbp != null
                        ? "Configured"
                        : "Unverified"
                    }
                    detail={
                      health
                        ? `Max trade ${formatGBP(health.max_trade_size_gbp)} · Daily loss ${formatGBP(health.max_daily_loss_gbp)}`
                        : "Awaiting engine"
                    }
                  />
                  <Row
                    name="Supabase"
                    status={
                      portfolio && !account.portfolioError
                        ? "Portfolio read verified"
                        : "Unverified"
                    }
                    detail="Per-user records"
                  />
                </tbody>
              </table>
            </div>
          </div>
          <div className="rounded-3xl border border-white/10 bg-white/[0.04] p-6">
            <h2 className="text-xl font-black">Risk Rules</h2>
            <p className="mt-3 text-sm leading-6 text-slate-400">
              Trade-size and daily-loss limits are enforced by the engine.
              Emergency Stop locks paper execution until reset. Live trading
              remains unavailable.
            </p>
          </div>
        </section>
        <section className="grid gap-6 lg:grid-cols-2">
          <div className="rounded-3xl border border-white/10 p-6">
            <h2 className="text-2xl font-black">Portfolio Allocation</h2>
            <div className="mt-6 space-y-4">
              {!portfolio ? (
                <p className="text-slate-400">{unavailable}</p>
              ) : (
                <>
                  <AllocationRow
                    label="Cash"
                    value={portfolio.cash}
                    total={portfolio.portfolio_value}
                  />
                  {holdings.map((holding) => (
                    <AllocationRow
                      key={holding.symbol}
                      label={holding.symbol}
                      value={holding.market_value_gbp}
                      total={portfolio.portfolio_value}
                    />
                  ))}
                </>
              )}
            </div>
          </div>
          <div className="rounded-3xl border border-white/10 p-6">
            <h2 className="text-2xl font-black">Performance</h2>
            <div className="mt-6 grid gap-4 sm:grid-cols-2">
              <Card
                label="Starting Balance"
                value={money(portfolio?.starting_balance_gbp)}
              />
              <Card
                label="Current Value"
                value={money(portfolio?.portfolio_value)}
              />
              <Card
                label="Total P&L"
                value={money(portfolio?.total_pnl, true)}
              />
              <Card
                label="Return"
                value={
                  portfolio
                    ? formatPercent(portfolio.return_percent)
                    : unavailable
                }
              />
            </div>
          </div>
        </section>
        <section className="rounded-3xl border border-white/10 p-6">
          <h2 className="text-2xl font-black">Open Positions</h2>
          <div className="mt-6 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr>
                  {[
                    "Asset",
                    "Quantity",
                    "Cost Basis",
                    "Avg Entry",
                    "Live Price",
                    "Value",
                    "P&L",
                    "Return",
                  ].map((label) => (
                    <th key={label} className="p-4">
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {!holdings.length ? (
                  <tr>
                    <td colSpan={8} className="p-4 text-slate-400">
                      {portfolio
                        ? "No open positions."
                        : account.loading && !account.authError
                          ? "Loading positions..."
                          : "Positions unavailable."}
                    </td>
                  </tr>
                ) : (
                  holdings.map((holding) => (
                    <tr
                      key={holding.symbol}
                      className="border-t border-white/10"
                    >
                      <td className="p-4 font-bold">{holding.symbol}</td>
                      <td className="p-4">{holding.quantity}</td>
                      <td className="p-4">
                        {formatGBP(holding.cost_basis_gbp)}
                      </td>
                      <td className="p-4">
                        {formatGBP(holding.average_entry)}
                      </td>
                      <td className="p-4">{formatGBP(holding.live_price)}</td>
                      <td className="p-4">
                        {formatGBP(holding.market_value_gbp)}
                      </td>
                      <td className="p-4">
                        {formatGBP(holding.unrealised_pnl_gbp, true)}
                      </td>
                      <td className="p-4">
                        {formatPercent(holding.return_percent)}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
        <section className="rounded-3xl border border-white/10 p-6">
          <div className="flex items-center justify-between">
            <h2 className="text-2xl font-black">Recent Paper Trades</h2>
            <Link href="/trades" className="text-cyan-300">
              View history
            </Link>
          </div>
          {account.tradesError && (
            <p role="alert" className="mt-3 text-red-300">
              {account.tradesError}
            </p>
          )}
          <div className="mt-6 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr>
                  {[
                    "Time (UTC)",
                    "Symbol",
                    "Side",
                    "Value",
                    "Cash",
                    "Status",
                  ].map((label) => (
                    <th key={label} className="p-4">
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {!account.trades.length ? (
                  <tr>
                    <td colSpan={6} className="p-4 text-slate-400">
                      {account.tradesLoading && !account.authError
                        ? "Loading trades..."
                        : account.tradesError || account.authError
                          ? "Trades unavailable."
                          : "No paper trades logged yet."}
                    </td>
                  </tr>
                ) : (
                  account.trades.map((trade) => (
                    <tr key={trade.id} className="border-t border-white/10">
                      <td className="p-4">
                        <button
                          type="button"
                          onClick={() => setSelectedTrade(trade)}
                          className="text-cyan-300 underline"
                        >
                          {new Date(trade.created_at).toLocaleString("en-GB", {
                            timeZone: "UTC",
                          })}
                        </button>
                      </td>
                      <td className="p-4">{trade.symbol}</td>
                      <td className="p-4">{trade.side.toUpperCase()}</td>
                      <td className="p-4">{formatGBP(trade.value_gbp)}</td>
                      <td className="p-4">{formatGBP(trade.cash_gbp)}</td>
                      <td className="p-4">{trade.status}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>
      {selectedTrade && selectedTrade.user_id === userId && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Trade details"
          className="fixed inset-0 z-50 flex justify-end bg-black/60"
        >
          <div className="h-full w-full max-w-lg overflow-y-auto bg-[#050b1f] p-8">
            <button
              type="button"
              onClick={() => setSelectedTrade(null)}
              className="rounded-xl border border-white/10 px-4 py-2"
            >
              Close
            </button>
            <h2 className="mt-8 text-3xl font-black">{selectedTrade.symbol}</h2>
            <div className="mt-8 space-y-4">
              <InfoRow label="Trade ID" value={selectedTrade.id} />
              <InfoRow label="Side" value={selectedTrade.side.toUpperCase()} />
              <InfoRow
                label="Quantity"
                value={String(selectedTrade.quantity)}
              />
              <InfoRow label="Price" value={formatGBP(selectedTrade.price)} />
              <InfoRow
                label="Value"
                value={formatGBP(selectedTrade.value_gbp)}
              />
              <InfoRow
                label="Cash After Trade"
                value={formatGBP(selectedTrade.cash_gbp)}
              />
              <InfoRow label="Status" value={selectedTrade.status} />
              <InfoRow label="Reason" value={selectedTrade.reason ?? "—"} />
            </div>
          </div>
        </div>
      )}
    </main>
  );
}

function Card({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-5">
      <p className="text-sm text-slate-400">{label}</p>
      <p className="mt-2 text-2xl font-black">{value}</p>
    </div>
  );
}
function Row({
  name,
  status,
  detail,
}: {
  name: string;
  status: string;
  detail: string;
}) {
  return (
    <tr className="border-t border-white/10">
      <td className="p-4 font-bold">{name}</td>
      <td className="p-4 text-cyan-300">{status}</td>
      <td className="p-4 text-slate-400">{detail}</td>
    </tr>
  );
}
function AllocationRow({
  label,
  value,
  total,
}: {
  label: string;
  value: number;
  total: number;
}) {
  const percent = total > 0 ? (value / total) * 100 : null;
  return (
    <div>
      <div className="flex justify-between text-sm">
        <span>{label}</span>
        <span className="text-slate-400">
          {formatGBP(value)} ·{" "}
          {percent == null ? "—" : `${percent.toFixed(1)}%`}
        </span>
      </div>
      <div className="mt-2 h-3 overflow-hidden rounded-full bg-white/10">
        <div
          className="h-full rounded-full bg-cyan-300"
          style={{ width: `${Math.max(0, Math.min(percent ?? 0, 100))}%` }}
        />
      </div>
    </div>
  );
}
function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="border-b border-white/10 pb-3">
      <p className="text-sm text-slate-400">{label}</p>
      <p className="mt-1 break-all font-bold">{value}</p>
    </div>
  );
}
