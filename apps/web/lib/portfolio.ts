export type Position = {
  symbol: string;
  quantity: number;
  average_entry: number;
  live_price: number;
  cost_basis_gbp: number;
  market_value_gbp: number;
  unrealised_pnl_gbp: number;
  return_percent: number;
};

export type PortfolioSummary = {
  user_id: string;
  as_of: string;
  starting_balance_gbp: number;
  cash: number;
  invested: number;
  market_value: number;
  portfolio_value: number;
  total_pnl: number;
  return_percent: number;
  open_positions: Position[];
  trade_count: number;
};

export type Snapshot = { portfolio_value: number; created_at: string };
export type HistoryState = {
  data: Snapshot[];
  loading: boolean;
  error: string | null;
  refreshing: boolean;
};
export type PaperTrade = {
  id: string;
  user_id: string;
  symbol: string;
  side: string;
  quantity: number | string;
  price: number | string;
  value_gbp: number | string;
  cash_gbp: number | string | null;
  reason: string | null;
  status: string;
  created_at: string;
};

export function finiteNumber(value: unknown): number | null {
  if (
    (typeof value !== "number" && typeof value !== "string") ||
    value === "" ||
    (typeof value === "string" && !value.trim())
  )
    return null;
  const amount = Number(value);
  return Number.isFinite(amount) ? amount : null;
}

export function formatGBP(
  value: unknown,
  signed = false,
  decimals = 2,
): string {
  const amount = finiteNumber(value);
  if (amount === null) return "—";
  return new Intl.NumberFormat("en-GB", {
    style: "currency",
    currency: "GBP",
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
    ...(signed ? { signDisplay: "exceptZero" as const } : {}),
  }).format(Object.is(amount, -0) ? 0 : amount);
}

export function formatPercent(value: unknown): string {
  const amount = finiteNumber(value);
  return amount === null
    ? "—"
    : `${amount > 0 ? "+" : ""}${amount.toFixed(2)}%`;
}

export function validatePortfolio(
  data: PortfolioSummary,
  userId: string,
): PortfolioSummary {
  const keys = [
    "starting_balance_gbp",
    "cash",
    "invested",
    "market_value",
    "portfolio_value",
    "total_pnl",
    "return_percent",
    "trade_count",
  ] as const;
  if (
    data.user_id !== userId ||
    keys.some(
      (key) => typeof data[key] !== "number" || !Number.isFinite(data[key]),
    ) ||
    !Array.isArray(data.open_positions) ||
    !Number.isFinite(Date.parse(data.as_of))
  ) {
    throw new Error("Trading engine returned an invalid portfolio summary.");
  }
  const positionKeys = [
    "quantity",
    "average_entry",
    "live_price",
    "cost_basis_gbp",
    "market_value_gbp",
    "unrealised_pnl_gbp",
    "return_percent",
  ] as const;
  if (
    data.open_positions.some(
      (position) =>
        !position ||
        typeof position.symbol !== "string" ||
        positionKeys.some(
          (key) =>
            typeof position[key] !== "number" ||
            !Number.isFinite(position[key]),
        ) ||
        position.quantity <= 0 ||
        position.live_price <= 0,
    )
  ) {
    throw new Error("Trading engine returned invalid portfolio positions.");
  }
  // Reject incomplete/mismatched payloads instead of deriving money from recent rows.
  if (
    data.starting_balance_gbp <= 0 ||
    Math.abs(data.cash + data.market_value - data.portfolio_value) > 0.02 ||
    Math.abs(
      data.portfolio_value - data.starting_balance_gbp - data.total_pnl,
    ) > 0.02 ||
    Math.abs(
      (data.total_pnl / data.starting_balance_gbp) * 100 - data.return_percent,
    ) > 0.01
  ) {
    throw new Error("Trading engine returned inconsistent portfolio totals.");
  }
  return data;
}

export function normalizeHistory(rows: unknown[], userId: string): Snapshot[] {
  const points = new Map<number, Snapshot>();
  for (const row of rows) {
    const value = row as Record<string, unknown>;
    if (!value || value.user_id !== userId)
      throw new Error(
        "Portfolio history ownership did not match the signed-in user.",
      );
    const amount = finiteNumber(value.portfolio_value);
    const time =
      typeof value.created_at === "string" ? Date.parse(value.created_at) : NaN;
    if (amount === null || !Number.isFinite(time))
      throw new Error("Portfolio history contains an invalid snapshot.");
    points.set(time, {
      portfolio_value: amount,
      created_at: new Date(time).toISOString(),
    });
  }
  return [...points.entries()]
    .sort(([a], [b]) => a - b)
    .map(([, point]) => point);
}

export function chartHistory(
  history: Snapshot[],
  portfolio: PortfolioSummary | null,
): Snapshot[] {
  if (!portfolio) return history;
  const time = Date.parse(portfolio.as_of);
  if (history.some((point) => Date.parse(point.created_at) > time))
    return history;
  const earlier = history.filter(
    (point) => Date.parse(point.created_at) < time,
  );
  return [
    ...earlier,
    { portfolio_value: portfolio.portfolio_value, created_at: portfolio.as_of },
  ];
}

export type PaperResult = {
  executed: boolean;
  reason?: string;
  warnings?: string[];
  decision?: { action?: string };
  trade?: { side?: string; symbol?: string; value_gbp?: number };
};
export function paperTradeMessage(data: PaperResult): string {
  if (typeof data.executed !== "boolean")
    throw new Error("Trading engine returned an invalid paper-trade result.");
  if (
    data.executed &&
    (!data.trade?.symbol ||
      !["buy", "sell"].includes(data.trade.side?.toLowerCase() ?? "") ||
      (finiteNumber(data.trade.value_gbp) ?? 0) <= 0)
  ) {
    throw new Error("Trading engine returned an invalid executed paper trade.");
  }
  const action =
    data.trade?.side?.toUpperCase() ??
    data.decision?.action?.toUpperCase() ??
    "Paper trade";
  const message = data.executed
    ? `Paper ${action} executed${data.trade?.symbol ? ` for ${data.trade.symbol}` : ""}${data.trade?.value_gbp != null ? ` (${formatGBP(data.trade.value_gbp)})` : ""}.`
    : `${action}: ${data.reason || "No paper trade executed."}`;
  return `${message}${data.warnings?.length ? ` Warning: ${data.warnings.join(" ")}` : ""}`;
}
