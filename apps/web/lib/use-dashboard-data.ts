"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { createClient } from "./supabase-browser";
import { authFetch } from "./auth-fetch";
import { readJson } from "./api";
import {
  chartHistory,
  normalizeHistory,
  validatePortfolio,
  type PortfolioSummary,
  type PaperTrade,
  type Snapshot,
} from "./portfolio";

export function useSignedInUser() {
  const [userId, setUserId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    let changed = false;
    try {
      const supabase = createClient();
      const {
        data: { subscription },
      } = supabase.auth.onAuthStateChange((event, session) => {
        if (!active || event === "INITIAL_SESSION") return;
        changed = true;
        setUserId(session?.user.id ?? null);
        setError(
          session ? null : "Please sign in to view your paper portfolio.",
        );
      });
      void supabase.auth
        .getUser()
        .then(({ data, error: authError }) => {
          if (!active || changed) return;
          setUserId(data.user?.id ?? null);
          setError(
            authError || !data.user
              ? "Please sign in to view your paper portfolio."
              : null,
          );
        })
        .catch(() => {
          if (active && !changed)
            setError("Unable to verify your session. Please sign in again.");
        });
      return () => {
        active = false;
        subscription.unsubscribe();
      };
    } catch (caught) {
      setError(
        caught instanceof Error
          ? caught.message
          : "Authentication is unavailable.",
      );
    }
    return () => {
      active = false;
    };
  }, []);
  return { userId, error };
}

export type EngineHealth = {
  status: string;
  paper_trading: boolean;
  storage?: string;
  max_trade_size_gbp?: number;
  max_daily_loss_gbp?: number;
};
type State = {
  owner: string | null;
  portfolio: PortfolioSummary | null;
  trades: PaperTrade[];
  history: Snapshot[];
  portfolioError: string | null;
  tradesError: string | null;
  historyError: string | null;
  loading: boolean;
  historyLoading: boolean;
  tradesLoading: boolean;
  refreshing: boolean;
};
const empty: State = {
  owner: null,
  portfolio: null,
  trades: [],
  history: [],
  portfolioError: null,
  tradesError: null,
  historyError: null,
  loading: true,
  historyLoading: true,
  tradesLoading: true,
  refreshing: false,
};
const message = (error: unknown) =>
  error instanceof Error ? error.message : "Unable to load account data.";

export function useDashboardData() {
  const { userId, error: authError } = useSignedInUser();
  const [state, setState] = useState<State>(empty);
  const [health, setHealth] = useState<EngineHealth | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const epoch = useRef(0);
  const flight = useRef<Promise<void> | null>(null);

  const refresh = useCallback(async () => {
    const currentEpoch = epoch.current;
    // Serialize refreshes, including a refresh after a paper-trade response.
    while (flight.current) await flight.current;
    if (epoch.current !== currentEpoch) return;
    const work = async () => {
      if (userId)
        setState((previous) => ({
          ...(previous.owner === userId ? previous : empty),
          owner: userId,
          refreshing: true,
        }));
      const healthWork = (async () =>
        readJson<EngineHealth>(
          await fetch("/api/trading/health", {
            cache: "no-store",
            signal: AbortSignal.timeout(35_000),
          }),
        ))().then((data) => {
        if (
          typeof data.paper_trading !== "boolean" ||
          data.status !== "healthy"
        )
          throw new Error("Trading engine is not ready.");
        return data;
      });
      // A failed health request must never complete portfolio loading.
      const healthDone = healthWork
        .then((data) => {
          if (epoch.current === currentEpoch) {
            setHealth(data);
            setHealthError(null);
          }
        })
        .catch((error) => {
          if (epoch.current === currentEpoch) {
            setHealth(null);
            setHealthError(message(error));
          }
        });
      if (!userId) {
        await healthDone;
        return;
      }

      const portfolioWork = (async () =>
        validatePortfolio(
          await readJson<PortfolioSummary>(
            await authFetch("/api/portfolio", { cache: "no-store" }),
          ),
          userId,
        ))();
      const historyWork = (async () => {
        const { data, error } = await createClient()
          .from("portfolio_history")
          .select("user_id,portfolio_value,created_at,id")
          .eq("user_id", userId)
          .order("created_at", { ascending: false })
          .order("id", { ascending: false })
          .limit(100)
          .abortSignal(AbortSignal.timeout(20_000));
        if (error) throw new Error(error.message);
        return normalizeHistory(data ?? [], userId);
      })();
      const tradesWork = (async () => {
        const { data, error } = await createClient()
          .from("paper_trade_logs")
          .select("*")
          .eq("user_id", userId)
          .order("created_at", { ascending: false })
          .order("id", { ascending: false })
          .limit(10)
          .abortSignal(AbortSignal.timeout(20_000));
        if (error) throw new Error(error.message);
        if (data?.some((row) => row.user_id !== userId))
          throw new Error("Trade ownership did not match the signed-in user.");
        return (data ?? []) as PaperTrade[];
      })();
      const update = (changes: Partial<State>) => {
        if (epoch.current === currentEpoch)
          setState((previous) => ({
            ...(previous.owner === userId ? previous : empty),
            owner: userId,
            ...changes,
          }));
      };
      // Each source finishes independently; both charts still consume one shared
      // series. A retrying recent-trades request must not hide a portfolio error.
      await Promise.all([
        portfolioWork
          .then((portfolio) =>
            update({ portfolio, portfolioError: null, loading: false }),
          )
          .catch((error) =>
            update({ portfolioError: message(error), loading: false }),
          ),
        historyWork
          .then((history) =>
            update({ history, historyError: null, historyLoading: false }),
          )
          .catch((error) =>
            update({ historyError: message(error), historyLoading: false }),
          ),
        tradesWork
          .then((trades) =>
            update({ trades, tradesError: null, tradesLoading: false }),
          )
          .catch((error) =>
            update({ tradesError: message(error), tradesLoading: false }),
          ),
        healthDone,
      ]);
      update({ refreshing: false });
    };
    const promise = work();
    flight.current = promise;
    try {
      await promise;
    } finally {
      if (flight.current === promise) flight.current = null;
    }
  }, [userId]);

  useEffect(() => {
    epoch.current += 1;
    flight.current = null;
    setState({ ...empty, owner: userId });
    void refresh();
    const timer = window.setInterval(() => {
      if (!flight.current) void refresh();
    }, 5000);
    return () => {
      epoch.current += 1;
      window.clearInterval(timer);
    };
  }, [refresh, userId]);

  const current = state.owner === userId ? state : empty;
  return {
    ...current,
    userId,
    authError,
    health,
    healthError,
    refresh,
    points: chartHistory(current.history, current.portfolio),
  };
}
