"use client";

import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatGBP, formatPercent } from "../lib/portfolio";
import { type ChartProps, formatTime, formatTimestamp } from "./PortfolioChart";

export default function EquityCurve({
  data,
  loading,
  refreshing,
  error,
  onRefresh,
}: ChartProps) {
  const first = data[0]?.portfolio_value;
  const current = data.at(-1)?.portfolio_value;
  const change = first != null && current != null ? current - first : null;
  const percent =
    change != null && first != null && first > 0
      ? (change / first) * 100
      : null;
  const points = data.map((point) => ({
    ...point,
    time: Date.parse(point.created_at),
  }));
  return (
    <section
      className="rounded-3xl border border-cyan-400/20 bg-gradient-to-br from-cyan-400/[0.08] to-fuchsia-500/[0.08] p-6"
      aria-label="Portfolio equity"
    >
      <div className="flex items-center justify-between gap-4">
        <h2 className="text-2xl font-black">Portfolio Equity</h2>
        <button
          type="button"
          disabled={refreshing}
          onClick={() => void onRefresh()}
          className="rounded-xl border border-white/10 px-3 py-2 text-xs font-bold disabled:opacity-50"
        >
          Refresh Curve
        </button>
      </div>
      {error && (
        <p role="alert" className="mt-4 text-sm text-red-300">
          {error}
          {data.length ? " Showing the last available values." : ""}
        </p>
      )}
      <div className="mt-6 grid gap-3 sm:grid-cols-3">
        <Metric
          label="Current Equity"
          value={formatGBP(current)}
          hint={
            data.at(-1)
              ? formatTimestamp(Date.parse(data.at(-1)!.created_at))
              : "Awaiting valuation"
          }
        />
        <Metric
          label="Period Change"
          value={formatGBP(change, true)}
          hint={formatPercent(percent)}
        />
        <Metric
          label="Data Points"
          value={loading ? "—" : String(data.length)}
          hint="Saved snapshots and current valuation"
        />
      </div>
      {loading ? (
        <p className="flex h-[320px] items-center justify-center text-slate-400">
          Loading equity history...
        </p>
      ) : !points.length ? (
        <p className="flex h-[320px] items-center justify-center text-slate-400">
          {error ? "Equity history unavailable." : "No portfolio history yet."}
        </p>
      ) : (
        <div className="mt-6 h-[320px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart
              data={points}
              margin={{ top: 20, right: 20, bottom: 5, left: 5 }}
            >
              <defs>
                <linearGradient id="equityGradient" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#22d3ee" stopOpacity={0.5} />
                  <stop offset="100%" stopColor="#22d3ee" stopOpacity={0.05} />
                </linearGradient>
              </defs>
              <CartesianGrid
                strokeDasharray="4 6"
                stroke="#334155"
                vertical={false}
              />
              <XAxis
                dataKey="time"
                type="number"
                scale="time"
                domain={["dataMin", "dataMax"]}
                tickFormatter={formatTime}
                minTickGap={30}
              />
              <YAxis
                domain={["auto", "auto"]}
                tickFormatter={(value) => formatGBP(value, false, 0)}
                width={90}
              />
              <ReferenceLine y={first} stroke="#64748b" strokeDasharray="5 5" />
              <Tooltip
                labelFormatter={(label) => formatTimestamp(Number(label))}
                formatter={(value) => [formatGBP(value), "Portfolio Value"]}
              />
              <Area
                type="linear"
                dataKey="portfolio_value"
                stroke="#22d3ee"
                strokeWidth={3}
                fill="url(#equityGradient)"
                dot={points.length <= 8}
                isAnimationActive={false}
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
      <p className="mt-4 text-xs text-slate-400">
        Refreshes with the portfolio every 5 seconds. A single valuation is
        shown as one point.
      </p>
    </section>
  );
}

function Metric({
  label,
  value,
  hint,
}: {
  label: string;
  value: string;
  hint: string;
}) {
  return (
    <div className="rounded-2xl border border-white/10 bg-black/20 p-4">
      <p className="text-xs text-slate-400">{label}</p>
      <p className="mt-2 text-xl font-black">{value}</p>
      <p className="mt-1 text-xs text-slate-400">{hint}</p>
    </div>
  );
}
