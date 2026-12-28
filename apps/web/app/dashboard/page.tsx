"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import AICommandCenter from "../../components/AICommandCenter";
import MarketIntelligence from "../../components/MarketIntelligence";
import AIWatchlist from "../../components/AIWatchlist";
import AutoTraderPanel from "../../components/AutoTraderPanel";
import PaperOrderPanel from "../../components/PaperOrderPanel";
import AIReasoningPanel from "../../components/AIReasoningPanel";
import AISignalFeed from "../../components/AISignalFeed";
import PortfolioChart from "../../components/PortfolioChart";
import EquityCurve from "../../components/EquityCurve";
import { createClient } from "../../lib/supabase-browser";
import { authFetch } from "../../lib/auth-fetch";
import { browserSignOutGuard } from "../../lib/auth-session-guard.mjs";

type EngineHealth = {
  status: string;
  paper_trading: boolean;
  cash_gbp: number;
  trades: number;
};

type PortfolioSummary = {
  cash: number;
  invested: number;
  market_value: number;
  portfolio_value: number;
  unrealized_pnl: number;
  total_pnl: number;
  return_percent: number;
  btc_price: number;
  open_position_count?: number;
};

function isPortfolioSummary(value: unknown): value is PortfolioSummary {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const data = value as Record<string, unknown>;
  return ["cash", "invested", "market_value", "portfolio_value", "unrealized_pnl", "total_pnl", "return_percent", "btc_price"].every(
    key => typeof data[key] === "number" && Number.isFinite(data[key])
  );
}

function money(value: number | null | undefined) {
  return value == null ? "Unavailable" : `£${value.toLocaleString("en-GB")}`;
}

function signed(value: number | null | undefined, currency: boolean) {
  return value == null ? "Unavailable" : `${value >= 0 ? "+" : ""}${currency ? "£" : ""}${value.toFixed(2)}${currency ? "" : "%"}`;
}

type PaperTrade = {
  id: string;
  symbol: string;
  side: string;
  quantity: string;
  price: string;
  value_gbp: string;
  status: string;
  reason: string | null;
  cash_gbp: string | null;
  created_at: string;
};

// One boundary owns the complete account-derived view, including every child
// subscription and selected-trade modal. Auth events invalidate it synchronously;
// verification runs in a later effect, never inside the Auth callback.
export default function DashboardPage() {
  const [owner, setOwner] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const [identity, setIdentity] = useState<"checking" | "signed-out" | "unavailable">("checking");
  const generation = useRef(0);
  const expectedOwner = useRef<string | null | undefined>(undefined);
  const listening = useRef(false);
  const signOutRequest = useRef<{ owner: string; valid: boolean } | null>(null);
  const [signingOut, setSigningOut] = useState(false);
  const [signOutMessage, setSignOutMessage] = useState("");

  async function signOut() {
    if (!owner || signOutRequest.current) return;
    const operation = { owner, valid: true };
    signOutRequest.current = operation;
    setSigningOut(true);
    setSignOutMessage("");
    const current = () => operation.valid && signOutRequest.current === operation;
    const timer = setTimeout(() => {
      if (!current()) return;
      operation.valid = false;
      // The SDK request may still finish. Do not issue another mutation until
      // reload has re-established the session, or claim a successful logout.
      setSignOutMessage("Sign-out could not be confirmed. Reload to check your session.");
    }, 10000);
    try {
      const client = createClient();
      const { data: identity, error: identityError } = await client.auth.getUser();
      if (!current()) return;
      if (identityError || identity.user?.id !== operation.owner) throw new Error("Identity changed");
      browserSignOutGuard.beginSignOut(operation.owner);
      try {
        const { error } = await client.auth.signOut({ scope: "local" });
        if (!current()) return;
        if (error) throw new Error("Sign-out unavailable");
        const { data, error: sessionError } = await client.auth.getSession();
        if (!current()) return;
        if (sessionError || data.session !== null) throw new Error("Sign-out not confirmed");
        window.location.assign("/login");
      } finally {
        browserSignOutGuard.endSignOut();
      }
    } catch {
      if (current()) {
        setSignOutMessage("Sign-out could not be confirmed. Reload to check your session.");
        // An uncertain mutation is not safe to retry against a changed session.
        operation.valid = false;
      }
    } finally { clearTimeout(timer); }
  }

  useEffect(() => {
    let active = true;
    try {
      const { data: { subscription } } = createClient().auth.onAuthStateChange((event, session) => {
        if (!active) return;
        if (event !== "SIGNED_OUT" && signOutRequest.current) {
          signOutRequest.current.valid = false;
          // Invalidate navigation, but retain the mutation lock: the original
          // SDK sign-out cannot be cancelled and may still be in flight.
          setSignOutMessage("Your session changed during sign-out. Reload to check your session.");
        }
        generation.current += 1;
        expectedOwner.current = event === "SIGNED_OUT" ? null : session?.user?.id ?? null;
        setOwner(null);
        setIdentity(expectedOwner.current === null ? "signed-out" : "checking");
        setRevision(value => value + 1);
      });
      listening.current = true;
      return () => { active = false; listening.current = false; generation.current += 1; if (signOutRequest.current) signOutRequest.current.valid = false; subscription.unsubscribe(); };
    } catch {
      setIdentity("unavailable");
      return () => { active = false; generation.current += 1; if (signOutRequest.current) signOutRequest.current.valid = false; };
    }
  }, []);

  useEffect(() => {
    const current = ++generation.current;
    let pending = true;
    if (!listening.current) { setIdentity("unavailable"); return; }
    if (expectedOwner.current === null) return;
    const timer = setTimeout(() => {
      if (pending && current === generation.current) {
        pending = false;
        setOwner(null);
        setIdentity("unavailable");
      }
    }, 10000);
    void (async () => {
      try {
        const { data, error } = await createClient().auth.getUser();
        if (!pending || current !== generation.current) return;
        if (error) throw new Error("Identity unavailable");
        if (!data.user) { setOwner(null); setIdentity("signed-out"); return; }
        if (expectedOwner.current !== undefined && expectedOwner.current !== data.user.id) throw new Error("Identity changed");
        setOwner(data.user.id);
      } catch {
        if (pending && current === generation.current) { setOwner(null); setIdentity("unavailable"); }
      } finally { pending = false; clearTimeout(timer); }
    })();
    return () => { pending = false; clearTimeout(timer); };
  }, [revision]);

  if (!owner) return <main className="mx-auto min-h-screen max-w-xl bg-[#020617] px-6 py-16 text-white"><p role="status">{
    signOutRequest.current ? "Sign-out is pending or unconfirmed. Reload to check your session before signing in again." : identity === "checking" ? "Checking your account..." : identity === "signed-out" ? "Sign in to view your dashboard." : "Account verification unavailable. Reload to retry."
  }</p>{signOutMessage && <p role="alert">{signOutMessage}</p>}{!signOutRequest.current && <Link href="/login">Sign in</Link>}</main>;
  return <><div className="mx-auto max-w-7xl px-6 pt-6"><button type="button" disabled={signingOut} onClick={() => void signOut()} className="rounded-xl border border-white/10 px-4 py-2 disabled:opacity-50">{signingOut ? signOutMessage ? "Sign-out unavailable" : "Signing out..." : "Sign out of this browser"}</button>{signOutMessage && <p role="alert">{signOutMessage}</p>}</div><DashboardContent key={`${owner}:${revision}`} /></>;
}

function DashboardContent() {
  const [health, setHealth] = useState<EngineHealth | null>(null);
  const [portfolio, setPortfolio] = useState<PortfolioSummary | null>(null);
  const [trades, setTrades] = useState<PaperTrade[]>([]);
  const [loading, setLoading] = useState(true);
  const [prices, setPrices] = useState<Record<string, number | null>>({});
  const [runningTrade, setRunningTrade] = useState(false);
  const [message, setMessage] = useState("");
  const [selectedTrade, setSelectedTrade] = useState<PaperTrade | null>(null);
  const [tradeRead, setTradeRead] = useState<"loading" | "confirmed" | "unavailable">("loading");
  const portfolioRequest = useRef(0);
  const healthRequest = useRef(0);
  const tradeRequest = useRef(0);

  async function loadHealth() {
    const requestNumber = ++healthRequest.current;
    try {
      const response = await fetch("/api/trading/health", { cache: "no-store", signal: AbortSignal.timeout(10000) });
      if (!response.ok) throw new Error("Health unavailable");
      const data: unknown = await response.json();
      if (!data || typeof data !== "object" || Array.isArray(data)
        || !("status" in data) || data.status !== "healthy"
        || !("paper_trading" in data) || data.paper_trading !== true) throw new Error("Paper health not confirmed");
      if (requestNumber === healthRequest.current) setHealth({ status: "healthy", paper_trading: true, cash_gbp: 0, trades: 0 });
    } catch {
      if (requestNumber === healthRequest.current) setHealth(null);
    } finally {
      if (requestNumber === healthRequest.current) setLoading(false);
    }
  }

  async function loadTrades() {
    const requestNumber = ++tradeRequest.current;
    try {
      const supabase = createClient();
      const { data, error } = await supabase
        .from("paper_trade_logs")
        .select("*")
        .order("created_at", { ascending: false })
        .limit(10);
      if (error || !Array.isArray(data)) throw new Error("Trade history unavailable");
      if (requestNumber === tradeRequest.current) {
        setTrades(data as PaperTrade[]);
        setTradeRead("confirmed");
      }
    } catch {
      if (requestNumber === tradeRequest.current) {
        setTrades([]);
        setSelectedTrade(null);
        setTradeRead("unavailable");
      }
    }
  }

  async function loadPrices() {
    try {
      const response = await fetch("/api/market/prices", { cache: "no-store" });
      const data = await response.json();
      setPrices(data);
    } catch {
      setPrices({});
    }
  }

  async function loadPortfolio() {
    const requestNumber = ++portfolioRequest.current;
    try {
      const response = await authFetch("/api/portfolio", {
        cache: "no-store", signal: AbortSignal.timeout(10000),
      });
      if (!response.ok) throw new Error("Portfolio unavailable");
      const data: unknown = await response.json();
      if (!isPortfolioSummary(data)) throw new Error("Invalid portfolio");
      if (requestNumber === portfolioRequest.current) setPortfolio(data);
    } catch {
      if (requestNumber === portfolioRequest.current) setPortfolio(null);
    }
  }

  async function refreshAll() {
    await Promise.all([loadHealth(), loadTrades(), loadPrices(), loadPortfolio()]);
  }

  async function runPaperTrade() {
    console.log("runPaperTrade clicked");

    setRunningTrade(true);
    setMessage("Authenticating paper-trade request...");

    try {
      const response = await authFetch(
        "/api/trading/run-paper",
        {
          method: "POST",
          cache: "no-store",
        }
      );

      const data = await response.json().catch(() => ({
        error: "Invalid response from trading engine.",
      }));

      console.log("run-paper response:", {
        status: response.status,
        data,
      });

      if (!response.ok) {
        throw new Error(
          data.detail ??
            data.error ??
            `Paper trade failed with status ${response.status}.`
        );
      }

      if (!data.executed) {
        setMessage(
          data.reason ??
            data.decision?.reason ??
            "No trade executed. The signal did not qualify."
        );
      } else {
        setMessage("Paper trade executed successfully.");
      }

      await refreshAll();
    } catch (error) {
      const message =
        error instanceof Error
          ? error.message
          : "Unknown paper-trade error.";

      console.error("runPaperTrade failed:", error);
      setMessage(`Paper trade failed: ${message}`);
    } finally {
      setRunningTrade(false);
    }
  }

  useEffect(() => {
    refreshAll();
    const interval = setInterval(refreshAll, 15000);
    return () => {
      clearInterval(interval);
      portfolioRequest.current += 1;
      healthRequest.current += 1;
      tradeRequest.current += 1;
    };
  }, []);

  const holdings = trades.reduce<Record<string, { symbol: string; quantity: number; cost: number }>>(
    (acc, trade) => {
      if (!acc[trade.symbol]) {
        acc[trade.symbol] = { symbol: trade.symbol, quantity: 0, cost: 0 };
      }

      const quantity = Number(trade.quantity || 0);
      const value = Number(trade.value_gbp || 0);

      if (trade.side.toLowerCase() === "buy") {
        acc[trade.symbol].quantity += quantity;
        acc[trade.symbol].cost += value;
      }

      if (trade.side.toLowerCase() === "sell") {
        acc[trade.symbol].quantity -= quantity;
        acc[trade.symbol].cost -= value;
      }

      return acc;
    },
    {}
  );

  const holdingRows = Object.values(holdings).filter((holding) => holding.quantity > 0);
  // Recent trade logs are partial history, not a complete account ledger.
  const portfolioValue = portfolio?.portfolio_value;
  const totalPnl = portfolio?.total_pnl;
  const totalReturn = portfolio?.return_percent;

  const online = health?.status === "healthy";

  return (
    <main className="min-h-screen bg-[#020617] text-white">
      <div className="mx-auto max-w-7xl px-6 py-8">
        <nav className="flex items-center justify-between">
          <Link href="/" className="text-2xl font-black">
            CryptoNinja <span className="text-cyan-300">AI</span>
          </Link>

          <div className="flex items-center gap-3">
            <Link href="/account" className="rounded-xl border border-white/10 px-5 py-3 text-sm font-bold hover:bg-white/10">
              Account
            </Link>

            <button className="rounded-xl border border-red-400/30 bg-red-400/10 px-5 py-3 text-sm font-black text-red-300">
              Emergency Stop
            </button>
          </div>
        </nav>

        <section className="mt-10">
          <p className="text-sm font-bold tracking-[0.35em] text-cyan-300">
            COMMAND CENTER
          </p>

          <div className="mt-4 flex flex-col justify-between gap-4 md:flex-row md:items-end">
            <div>
              <h1 className="text-5xl font-black">CryptoNinja AI Dashboard</h1>
              <p className="mt-3 text-slate-400">
                Live paper trades, Supabase history, risk controls and bot activity.
              </p>
            </div>

            <div className={`rounded-full border px-5 py-3 text-sm font-black ${
              online
                ? "border-emerald-400/30 bg-emerald-400/10 text-emerald-300"
                : "border-red-400/30 bg-red-400/10 text-red-300"
            }`}>
              {online ? "â— Engine Online" : "â— Engine Offline"}
            </div>
          </div>
        </section>

        <MarketIntelligence />

        <div className="mt-8">
          <AICommandCenter online={online} />
        </div>

        <div className="mt-8">
          <AIReasoningPanel />

        <div className="mt-8">
          <AIWatchlist />

        <div className="mt-8">
          <AutoTraderPanel />
        </div>

        <PaperOrderPanel online={online} onFilled={refreshAll} />
        </div>
        </div>

        <div className="mt-8">
          <AISignalFeed />

        <div className="mt-8">
          <PortfolioChart />
        </div>
        </div>

        <section className="mt-8 grid gap-4 md:grid-cols-4">
          <Card label="Portfolio Value" value={loading ? "Loading..." : money(portfolioValue)} />
          <Card label="Cash" value={money(portfolio?.cash)} />
          <Card label="Invested" value={money(portfolio?.invested)} />
          <Card label="Total P&L" value={signed(totalPnl, true)} />
          <Card label="Return" value={signed(totalReturn, false)} />
          <Card label="Open Positions" value={typeof portfolio?.open_position_count === "number" && Number.isSafeInteger(portfolio.open_position_count) && portfolio.open_position_count >= 0 ? String(portfolio.open_position_count) : "Not supplied"} />
          <Card label="Recent Saved Trades" value={tradeRead === "confirmed" ? String(trades.length) : tradeRead === "loading" ? "Loading..." : "Unavailable"} />
          <Card label="Risk" value="Not verified" />
        </section>

        <div className="mt-8">
  <EquityCurve />
</div>

<section className="mt-8 grid gap-6 lg:grid-cols-3">
          <div className="rounded-3xl border border-white/10 bg-white/[0.04] p-6 lg:col-span-2">
            <div className="flex items-center justify-between">
              <h2 className="text-2xl font-black">Trading Engine</h2>

              <button
                onClick={runPaperTrade}
                disabled={runningTrade || !online}
                className="rounded-xl bg-cyan-300 px-5 py-3 font-black text-slate-950 disabled:opacity-50"
              >
                {runningTrade ? "Running..." : "Run Paper Trade"}
              </button>
            </div>

            {message && (
              <p className="mt-4 rounded-xl border border-white/10 bg-black/20 p-4 text-sm text-slate-300">
                {message}
              </p>
            )}

            <div className="mt-6 overflow-hidden rounded-2xl border border-white/10">
              <table className="w-full text-left text-sm">
                <thead className="bg-white/[0.04] text-slate-400">
                  <tr>
                    <th className="p-4">System</th>
                    <th className="p-4">Status</th>
                    <th className="p-4">Details</th>
                  </tr>
                </thead>
                <tbody>
                  <Row name="Trading Engine" status={online ? "Online" : "Offline"} detail="FastAPI service" />
                  <Row name="Paper Broker" status="Paper only" detail="Simulated execution only; broker activity not verified" />
                  <Row name="Risk Engine" status="Not verified" detail="Health does not verify risk controls" />
                  <Row name="Supabase" status={tradeRead === "confirmed" ? "Read confirmed" : tradeRead === "loading" ? "Checking" : "Unavailable"} detail="Latest paper trade history read" />
                </tbody>
              </table>
            </div>
          </div>

          <div className="space-y-6">
            <Panel title="AI Market Brief">
              No market brief is supplied by the health check. See the analysis panel for separately reported engine analysis.
            </Panel>

            <Panel title="Risk Rules">
              PAPER ONLY. Runtime trade-size and daily-loss controls have not been verified by this dashboard.
            </Panel>

            <Panel title="Next Build">
              Connect Coinbase market data, then convert paper logs into portfolio analytics.
            </Panel>
          </div>
        </section>

        <section className="mt-8 grid gap-6 lg:grid-cols-2">
          <div className="rounded-3xl border border-white/10 bg-white/[0.04] p-6">
            <h2 className="text-2xl font-black">Portfolio Allocation</h2>

            <div className="mt-6 space-y-4">
              {portfolio ? <>
                <AllocationRow label="Cash" value={portfolio.cash} total={portfolio.portfolio_value} />
                <AllocationRow label="Holdings" value={portfolio.market_value} total={portfolio.portfolio_value} />
              </> : <p className="text-slate-400">Portfolio allocation unavailable.</p>}
            </div>
          </div>

          <div className="rounded-3xl border border-white/10 bg-white/[0.04] p-6">
            <h2 className="text-2xl font-black">Performance</h2>

            <div className="mt-6 grid gap-4 sm:grid-cols-2">
              <Card label="Starting Balance" value="Not supplied" />
              <Card label="Current Value" value={money(portfolioValue)} />
              <Card label="Total P&L" value={signed(totalPnl, true)} />
              <Card label="Return" value={signed(totalReturn, false)} />
            </div>
          </div>
        </section>

        <section className="mt-8 rounded-3xl border border-white/10 bg-white/[0.04] p-6">
          <h2 className="text-2xl font-black">Positions from Recent Trade History</h2>
          <p className="mt-2 text-sm text-amber-300">Estimates reconstructed from the latest 10 saved paper trades. This is partial history, not the complete portfolio.</p>

          <div className="mt-6 overflow-hidden rounded-2xl border border-white/10">
            <table className="w-full text-left text-sm">
              <thead className="bg-white/[0.04] text-slate-400">
                <tr>
                  <th className="p-4">Asset</th>
                  <th className="p-4">Quantity</th>
                  <th className="p-4">Cost Basis</th>
                  <th className="p-4">Avg Entry</th>
                  <th className="p-4">Live Price</th>
                  <th className="p-4">Value</th>
                  <th className="p-4">P&L</th>
                  <th className="p-4">Return</th>
                  <th className="p-4">Status</th>
                </tr>
              </thead>
              <tbody>
                {holdingRows.length === 0 ? (
                  <tr>
                    <td className="p-4 text-slate-400" colSpan={8}>
                      No open positions yet.
                    </td>
                  </tr>
                ) : (
                  holdingRows.map((holding) => (
                    <tr key={holding.symbol} className="border-t border-white/10">
                      <td className="p-4 font-bold">{holding.symbol}</td>
                      <td className="p-4">{holding.quantity}</td>
                      <td className="p-4">Â£{holding.cost.toFixed(2)}</td>
                      <td className="p-4">
                        Â£{(holding.cost / holding.quantity).toLocaleString()}
                      </td>
                      <td className="p-4">
                        Â£{Number(prices[holding.symbol] ?? holding.cost / holding.quantity).toLocaleString()}
                      </td>
                      <td className="p-4">
                        Â£{(holding.quantity * Number(prices[holding.symbol] ?? holding.cost / holding.quantity)).toFixed(2)}
                      </td>
                      <td
                        className={`p-4 ${
                          holding.quantity * Number(prices[holding.symbol] ?? holding.cost / holding.quantity) - holding.cost >= 0
                            ? "text-emerald-300"
                            : "text-red-300"
                        }`}
                      >
                        {holding.quantity * Number(prices[holding.symbol] ?? holding.cost / holding.quantity) - holding.cost >= 0 ? "+" : ""}
                        Â£{((holding.quantity * Number(prices[holding.symbol] ?? holding.cost / holding.quantity)) - holding.cost).toFixed(2)}
                      </td>
                      <td
                        className={`p-4 ${
                          ((holding.quantity * Number(prices[holding.symbol] ?? holding.cost / holding.quantity) - holding.cost) / holding.cost) * 100 >= 0
                            ? "text-emerald-300"
                            : "text-red-300"
                        }`}
                      >
                        {(((holding.quantity * Number(prices[holding.symbol] ?? holding.cost / holding.quantity) - holding.cost) / holding.cost) * 100) >= 0 ? "+" : ""}
                        {(((holding.quantity * Number(prices[holding.symbol] ?? holding.cost / holding.quantity) - holding.cost) / holding.cost) * 100).toFixed(2)}%
                      </td>
                      <td className="p-4 text-emerald-300">Open</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section className="mt-8 rounded-3xl border border-white/10 bg-white/[0.04] p-6">
          <h2 className="text-2xl font-black">Recent Paper Trades</h2>

          <div className="mt-6 overflow-hidden rounded-2xl border border-white/10">
            <table className="w-full text-left text-sm">
              <thead className="bg-white/[0.04] text-slate-400">
                <tr>
                  <th className="p-4">Time</th>
                  <th className="p-4">Symbol</th>
                  <th className="p-4">Side</th>
                  <th className="p-4">Value</th>
                  <th className="p-4">Cash</th>
                  <th className="p-4">Status</th>
                </tr>
              </thead>
              <tbody>
                {trades.length === 0 ? (
                  <tr>
                    <td className="p-4 text-slate-400" colSpan={6}>
                      {tradeRead === "unavailable" ? "Trade history unavailable. Retry when the connection is restored." : tradeRead === "loading" ? "Loading trade history..." : "No paper trades logged yet."}
                    </td>
                  </tr>
                ) : (
                  trades.map((trade) => (
                    <tr
                      key={trade.id}
                      onClick={() => setSelectedTrade(trade)}
                      className="cursor-pointer border-t border-white/10 hover:bg-white/5"
                    >
                      <td className="p-4 text-slate-400">
                        {new Date(trade.created_at).toLocaleString()}
                      </td>
                      <td className="p-4 font-bold">{trade.symbol}</td>
                      <td className="p-4 text-cyan-300">{trade.side.toUpperCase()}</td>
                      <td className="p-4">Â£{Number(trade.value_gbp).toFixed(2)}</td>
                      <td className="p-4">Â£{Number(trade.cash_gbp ?? 0).toLocaleString()}</td>
                      <td className="p-4 text-emerald-300">{trade.status}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      {selectedTrade && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/60">
          <div className="h-full w-full max-w-lg overflow-y-auto border-l border-white/10 bg-[#050b1f] p-8 shadow-2xl">
            <button
              onClick={() => setSelectedTrade(null)}
              className="rounded-xl border border-white/10 px-4 py-2 font-bold hover:bg-white/10"
            >
              Close
            </button>

            <p className="mt-8 text-sm font-bold tracking-[0.35em] text-cyan-300">
              TRADE DETAILS
            </p>

            <h2 className="mt-3 text-4xl font-black">{selectedTrade.symbol}</h2>

            <div className="mt-8 space-y-4">
              <InfoRow label="Trade ID" value={selectedTrade.id} />
              <InfoRow label="Side" value={selectedTrade.side.toUpperCase()} />
              <InfoRow label="Quantity" value={selectedTrade.quantity} />
              <InfoRow label="Price" value={`Â£${selectedTrade.price}`} />
              <InfoRow label="Value" value={`Â£${selectedTrade.value_gbp}`} />
              <InfoRow label="Cash After Trade" value={`Â£${selectedTrade.cash_gbp ?? "0"}`} />
              <InfoRow label="Status" value={selectedTrade.status} />
              <InfoRow label="Reason" value={selectedTrade.reason ?? "-"} />
              <InfoRow label="Time" value={new Date(selectedTrade.created_at).toLocaleString()} />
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

function Row({ name, status, detail }: { name: string; status: string; detail: string }) {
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
  const percentage = total > 0 ? (value / total) * 100 : 0;

  return (
    <div>
      <div className="flex items-center justify-between text-sm">
        <span className="font-bold text-white">{label}</span>
        <span className="text-slate-400">
          Â£{value.toFixed(2)} Â· {percentage.toFixed(1)}%
        </span>
      </div>
      <div className="mt-2 h-3 overflow-hidden rounded-full bg-white/10">
        <div
          className="h-full rounded-full bg-cyan-300"
          style={{ width: `${Math.min(percentage, 100)}%` }}
        />
      </div>
    </div>
  );
}

function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="border-b border-white/10 pb-3">
      <p className="text-sm text-slate-400">{label}</p>
      <p className="mt-1 break-all font-bold text-white">{value}</p>
    </div>
  );
}

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-3xl border border-white/10 bg-white/[0.04] p-6">
      <h2 className="text-xl font-black">{title}</h2>
      <p className="mt-3 text-sm leading-6 text-slate-400">{children}</p>
    </div>
  );
}

















