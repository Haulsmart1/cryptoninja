"use client";

import { FormEvent, useState } from "react";
import { authFetch } from "../lib/auth-fetch";

export default function PaperOrderPanel({
  online,
  onFilled,
}: {
  online: boolean;
  onFilled?: () => Promise<void> | void;
}) {
  const [amount, setAmount] = useState("1.00");
  const [side, setSide] = useState<"buy" | "sell">("buy");
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setMessage("");

    try {
      const amountGbp = Number(amount);
      const response = await authFetch("/api/trading/paper-order", {
        method: "POST",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          symbol: "BTC-GBP",
          side,
          amount_gbp: amountGbp,
        }),
      });

      const data = await response.json().catch(() => ({
        error: "Invalid response from trading engine.",
      }));

      if (!response.ok) {
        throw new Error(
          data.detail ?? data.error ?? "Paper order was rejected.",
        );
      }

      setMessage(
        `Saved paper ${side} for £${Number(data.trade?.value_gbp ?? amountGbp).toFixed(2)}. Cash is now £${Number(data.cash_gbp).toFixed(2)}.`,
      );
      await onFilled?.();
    } catch (error) {
      setMessage(
        error instanceof Error
          ? error.message
          : "Paper order failed.",
      );
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="mt-8 rounded-3xl border border-white/10 bg-white/[0.04] p-6">
      <h2 className="text-2xl font-black">Place a simulated order</h2>
      <p className="mt-2 text-sm text-slate-400">
        Paper only. Choose an amount up to £1. Invalid or oversize orders are rejected and do not change the ledger.
      </p>
      <form className="mt-6 grid gap-4 md:grid-cols-4" onSubmit={(event) => void submit(event)}>
        <label className="text-sm text-slate-300">
          Side
          <select
            className="mt-2 w-full rounded-xl border border-white/10 bg-black/30 px-4 py-3 text-white"
            value={side}
            onChange={(event) => setSide(event.target.value as "buy" | "sell")}
          >
            <option value="buy">Buy</option>
            <option value="sell">Sell</option>
          </select>
        </label>
        <label className="text-sm text-slate-300">
          Amount (£)
          <input
            className="mt-2 w-full rounded-xl border border-white/10 bg-black/30 px-4 py-3 text-white"
            type="number"
            min="0.01"
            max="1"
            step="0.01"
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
          />
        </label>
        <div className="flex items-end">
          <button
            type="submit"
            disabled={pending || !online}
            className="w-full rounded-xl bg-cyan-300 px-5 py-3 font-black text-slate-950 disabled:opacity-50"
          >
            {pending ? "Saving..." : "Place paper order"}
          </button>
        </div>
      </form>
      {message && (
        <p className="mt-4 rounded-xl border border-white/10 bg-black/20 p-4 text-sm text-slate-300">
          {message}
        </p>
      )}
    </section>
  );
}
