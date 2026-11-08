"use client";

import { useCallback, useEffect, useState } from "react";
import { readJson } from "../lib/api";

type Analysis = {
  symbol: string;
  action: string;
  confidence: number;
  trend: string;
  momentum: string;
  rsi: number;
  reason: string;
};

export default function AIReasoningPanel() {
  const [analysis, setAnalysis] = useState<Analysis | null>(null);

  const [error, setError] = useState("");

  const loadAnalysis = useCallback(async () => {
    try {
      const response = await fetch("/api/trading/analysis/BTC-GBP", {
        cache: "no-store",
        signal: AbortSignal.timeout(35_000),
      });

      setAnalysis(await readJson<Analysis>(response));
      setError("");
    } catch (caught) {
      setError(
        caught instanceof Error
          ? caught.message
          : "Market analysis unavailable.",
      );
    }
  }, []);

  useEffect(() => {
    loadAnalysis();

    const timer = setInterval(loadAnalysis, 5000);

    return () => clearInterval(timer);
  }, [loadAnalysis]);

  if (!analysis) {
    return (
      <div className="rounded-3xl border border-cyan-400/20 bg-cyan-500/5 p-6">
        {error ? `AI analysis unavailable: ${error}` : "Loading AI Analysis..."}
      </div>
    );
  }

  return (
    <div className="rounded-3xl border border-cyan-400/20 bg-cyan-500/5 p-6">
      <h2 className="text-2xl font-black text-cyan-300">
        🧠 AI Market Analysis
      </h2>

      {error && (
        <p role="alert" className="mt-3 text-red-300">
          {error} Showing the last available analysis.
        </p>
      )}
      <div className="mt-6 space-y-4">
        <Metric
          title="Market signal"
          value={`${analysis.action} ${analysis.symbol}`}
        />
        <Metric title="Confidence" value={`${analysis.confidence}%`} />
        <Metric title="Trend" value={analysis.trend} />
        <Metric title="Momentum" value={analysis.momentum} />
        <Metric
          title="RSI"
          value={
            typeof analysis.rsi === "number" ? analysis.rsi.toFixed(1) : "—"
          }
        />

        <div className="rounded-xl bg-black/20 p-4">
          <p className="text-xs text-slate-400">Reason</p>
          <p className="mt-2 text-sm">{analysis.reason}</p>
        </div>
      </div>
    </div>
  );
}

function Metric({ title, value }: { title: string; value: string }) {
  return (
    <div className="rounded-xl bg-black/20 p-4">
      <p className="text-xs text-slate-400">{title}</p>
      <p className="mt-1 font-black">{value}</p>
    </div>
  );
}
