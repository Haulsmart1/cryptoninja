"use client";

import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatGBP, type HistoryState } from "../lib/portfolio";

export type ChartProps = HistoryState & { onRefresh: () => Promise<void> };
export const formatTime = (value: number) =>
  new Date(value).toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "UTC",
  });
export const formatTimestamp = (value: number) =>
  new Date(value).toLocaleString("en-GB", { timeZone: "UTC" }) + " UTC";

export default function PortfolioChart({
  data,
  loading,
  refreshing,
  error,
  onRefresh,
}: ChartProps) {
  const points = data.map((point) => ({
    ...point,
    time: Date.parse(point.created_at),
  }));
  return (
    <section
      className="rounded-3xl border border-white/10 bg-white/[0.04] p-6"
      aria-label="Portfolio performance"
    >
      <div className="mb-4 flex items-center justify-between gap-4">
        <h2 className="text-2xl font-black">Portfolio Performance</h2>
        <button
          type="button"
          disabled={refreshing}
          onClick={() => void onRefresh()}
          className="rounded-xl border border-white/10 px-3 py-2 text-xs font-bold disabled:opacity-50"
        >
          {refreshing ? "Refreshing..." : "Refresh"}
        </button>
      </div>
      {error && (
        <p role="alert" className="mb-4 text-sm text-red-300">
          {error}
          {data.length ? " Showing the last available values." : ""}
        </p>
      )}
      {loading ? (
        <p className="flex h-[300px] items-center justify-center text-slate-400">
          Loading portfolio history...
        </p>
      ) : !points.length ? (
        <p className="flex h-[300px] items-center justify-center text-slate-400">
          {error
            ? "Portfolio history unavailable."
            : "No portfolio history yet."}
        </p>
      ) : (
        <div className="h-[300px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart
              data={points}
              margin={{ top: 10, right: 20, bottom: 10, left: 10 }}
            >
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
              <XAxis
                dataKey="time"
                type="number"
                scale="time"
                domain={["dataMin", "dataMax"]}
                tickFormatter={formatTime}
                minTickGap={24}
              />
              <YAxis
                domain={["auto", "auto"]}
                tickFormatter={(value) => formatGBP(value, false, 0)}
                width={90}
              />
              <Tooltip
                labelFormatter={(label) => formatTimestamp(Number(label))}
                formatter={(value) => [formatGBP(value), "Portfolio Value"]}
              />
              <Line
                type="linear"
                dataKey="portfolio_value"
                stroke="#22d3ee"
                strokeWidth={3}
                dot={points.length <= 8}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
      <p className="mt-3 text-xs text-slate-400">
        Latest 100 saved snapshots and the current verified valuation. Times in
        UTC.
      </p>
    </section>
  );
}
