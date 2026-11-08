"use client";

import { useEffect, useState } from "react";
import { readJson } from "../lib/api";
import { formatGBP, type PortfolioSummary } from "../lib/portfolio";
import type { EngineHealth } from "../lib/use-dashboard-data";

export default function MarketIntelligence({
  portfolio,
  health,
}: {
  portfolio: PortfolioSummary | null;
  health: EngineHealth | null;
}) {
  const [prices, setPrices] = useState<Record<string, number | null>>({});
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    let pending = false;
    async function load() {
      if (pending) return;
      pending = true;
      try {
        const data = await readJson<Record<string, number | null>>(
          await fetch("/api/market/prices", {
            cache: "no-store",
            signal: AbortSignal.timeout(20_000),
          }),
        );
        if (active) {
          setPrices(data);
          setError(null);
        }
      } catch (caught) {
        if (active)
          setError(
            caught instanceof Error ? caught.message : "Prices unavailable.",
          );
      } finally {
        pending = false;
      }
    }
    void load();
    const timer = setInterval(() => void load(), 5000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);
  const cards = [
    ["BTC", formatGBP(prices["BTC-GBP"])],
    ["ETH", formatGBP(prices["ETH-GBP"])],
    ["SOL", formatGBP(prices["SOL-GBP"])],
    ["Portfolio", formatGBP(portfolio?.portfolio_value)],
    ["Engine", health?.status === "healthy" ? "ONLINE" : "Unavailable"],
    ["Mode", health?.paper_trading === true ? "Paper only" : "Unverified"],
  ];
  return (
    <section aria-label="Market intelligence">
      <div className="grid gap-4 md:grid-cols-6">
        {cards.map(([title, value]) => (
          <div
            key={title}
            className="rounded-2xl border border-cyan-400/20 bg-white/[0.04] p-4"
          >
            <p className="text-xs uppercase text-slate-400">{title}</p>
            <p className="mt-2 text-xl font-black text-cyan-300">{value}</p>
          </div>
        ))}
      </div>
      {error && (
        <p role="alert" className="mt-3 text-sm text-red-300">
          Market prices: {error} Displayed quotes may be stale.
        </p>
      )}
    </section>
  );
}
