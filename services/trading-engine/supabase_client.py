from uuid import UUID

import httpx


class StorageError(RuntimeError):
    pass


class SupabaseLogger:
    """Server-only writes. The owner always comes from verified Supabase auth."""
    def __init__(self, supabase_url: str, service_key: str):
        self.supabase_url = supabase_url.rstrip("/")
        self.service_key = service_key

    async def _insert(self, table: str, user_id: str, payload: dict) -> list:
        if not self.supabase_url or not self.service_key:
            raise StorageError("Supabase persistence is not configured.")
        UUID(user_id)
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.post(f"{self.supabase_url}/rest/v1/{table}", headers={
                    "apikey": self.service_key, "Authorization": f"Bearer {self.service_key}",
                    "Content-Type": "application/json", "Prefer": "return=representation",
                }, json={**payload, "user_id": user_id})
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, list) or len(data) != 1 or data[0].get("user_id") != user_id:
                raise ValueError("Insert acknowledgement is invalid.")
            return data
        except (httpx.HTTPError, ValueError, TypeError, AttributeError) as error:
            # Do not include database bodies, tokens or HTTP URLs in client errors/logs.
            raise StorageError(f"Unable to confirm {table} persistence.") from error

    async def log_ai_signal(self, user_id: str, signal: dict, executed: bool) -> None:
        await self._insert("ai_signals", user_id, {
            "symbol": signal["symbol"], "action": signal["side"].upper(),
            "confidence": signal.get("confidence", 0), "reason": signal["reason"], "executed": executed,
        })

    async def log_ai_memory(self, user_id: str, decision: dict, portfolio_snapshot: dict, executed: bool) -> None:
        await self._insert("ai_memories", user_id, {
            "symbol": decision.get("symbol", "BTC-GBP"), "action": str(decision.get("action", "HOLD")).upper(),
            "confidence": max(0, min(int(decision.get("confidence", 0)), 100)), "executed": executed,
            "reason": decision.get("reason") or "; ".join(str(reason) for reason in decision.get("reasons", [])),
            "entry_price": decision.get("price"),
            "market_snapshot": {key: decision.get(key) for key in ("trend", "momentum", "market_regime", "risk_score", "price", "sma20", "rsi")},
            "portfolio_snapshot": {key: portfolio_snapshot.get(key) for key in ("portfolio_value", "cash", "invested", "market_value", "total_pnl", "return_percent")},
        })

    async def log_paper_trade(self, user_id: str, trade: dict, cash_gbp: float) -> None:
        rows = await self._insert("paper_trade_logs", user_id, {
            "engine_trade_id": trade["id"],
            **{key: trade[key] for key in ("symbol", "side", "quantity", "price", "value_gbp", "status", "reason", "created_at")},
            "cash_gbp": cash_gbp,
        })
        if rows[0].get("engine_trade_id") != trade["id"]:
            raise StorageError("Paper trade persistence could not be confirmed.")

    async def log_portfolio_snapshot(self, user_id: str, snapshot: dict) -> None:
        if snapshot.get("btc_price") is None:
            raise StorageError("Portfolio snapshot requires a valid BTC quote.")
        await self._insert("portfolio_history", user_id, {
            **{key: snapshot[key] for key in ("portfolio_value", "cash", "invested", "unrealized_pnl", "btc_price")},
            "created_at": snapshot["as_of"],
        })
