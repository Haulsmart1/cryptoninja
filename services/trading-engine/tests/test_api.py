import json
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

import auth
import main
from config import settings
from supabase_client import SupabaseLogger

ALICE = "00000000-0000-0000-0000-000000000001"
BOB = "00000000-0000-0000-0000-000000000002"


class EngineApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        main.execution_locks.clear()
        main.auto_traders._traders.clear()
        auth._user_tokens.clear()
        self.trades = []
        self.writes = []
        self.fail_table = None
        self.auth_status = 200
        self.decision = {"symbol": "BTC-GBP", "action": "BUY", "price": 50000, "position_size_gbp": 200, "confidence": 90, "risk_score": 20, "reasons": ["Qualified test fixture."]}
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test")
        real_async, real_sync = httpx.AsyncClient, httpx.Client
        self.patches = [
            patch.object(settings, "supabase_url", "https://db.example"),
            patch.object(settings, "supabase_service_key", "test-server-key"),
            patch.object(settings, "paper_trading", True),
            patch.object(settings, "starting_balance_gbp", 10000),
            patch.object(main, "logger", SupabaseLogger("https://db.example", "test-server-key")),
            patch("auth.httpx.AsyncClient", side_effect=lambda **kwargs: real_async(transport=httpx.MockTransport(self.remote), **kwargs)),
            patch("portfolio_service.httpx.Client", side_effect=lambda **kwargs: real_sync(transport=httpx.MockTransport(self.remote), **kwargs)),
            patch("portfolio.get_price", return_value=50000),
            patch("main.make_decision", side_effect=lambda _: self.decision.copy()),
            patch("auto_trader.make_decision", side_effect=lambda _: self.decision.copy()),
        ]
        for item in self.patches:
            item.start()

    async def asyncTearDown(self):
        await main.auto_traders.shutdown()
        await self.client.aclose()
        for item in reversed(self.patches):
            item.stop()

    def remote(self, request):
        token = request.headers.get("authorization", "")
        user = ALICE if token == "Bearer alice-token" else BOB if token == "Bearer bob-token" else None
        if request.url.path == "/auth/v1/user":
            return httpx.Response(self.auth_status if user else 401, json={"id": user})
        table = request.url.path.rsplit("/", 1)[-1]
        if request.method == "GET":
            if not user:
                return httpx.Response(401, json={})
            rows = [trade for trade in self.trades if trade["user_id"] == user]
            self.assertEqual(request.url.params["user_id"], f"eq.{user}")
            offset = int(request.url.params.get("offset", 0))
            return httpx.Response(200, json=rows[offset:offset + 500])
        self.assertEqual(token, "Bearer test-server-key")
        payload = json.loads(request.content)
        self.assertIn(payload["user_id"], {ALICE, BOB})
        if table == self.fail_table:
            return httpx.Response(500, json={"detail": "sensitive internal error"})
        row = {"id": str(uuid4()), **payload}
        self.writes.append((table, row))
        if table == "paper_trade_logs":
            self.trades.append(row)
        return httpx.Response(201, json=[row])

    async def request(self, path, method="GET", user="alice"):
        return await self.client.request(method, path, headers={"Authorization": f"Bearer {user}-token"} if user else {})

    async def test_private_routes_require_verified_auth_and_reject_expired_tokens(self):
        for path, method in [("/portfolio", "GET"), ("/paper/run-once", "POST"), ("/autotrader/start", "POST"), ("/autotrader/stop", "POST"), ("/autotrader/status", "GET"), ("/autotrader/emergency-stop", "POST"), ("/autotrader/reset-emergency-stop", "POST")]:
            with self.subTest(path=path):
                self.assertEqual((await self.request(path, method, None)).status_code, 401)
        self.auth_status = 401
        self.assertEqual((await self.request("/portfolio")).status_code, 401)
        self.assertFalse(self.writes)
        self.auth_status = 503
        self.assertEqual((await self.request("/portfolio")).status_code, 503)

    async def test_buy_persists_then_portfolio_and_history_conserve_equity(self):
        response = await self.request("/paper/run-once", "POST")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["executed"])
        self.assertLessEqual(response.json()["trade"]["value_gbp"], 100)
        self.assertEqual(len(self.trades), 1)
        portfolio = (await self.request("/portfolio")).json()
        self.assertEqual(portfolio["cash"], 9900)
        self.assertEqual(portfolio["portfolio_value"], 10000)
        snapshots = [row for table, row in self.writes if table == "portfolio_history"]
        self.assertEqual(len(snapshots), 2)
        self.assertEqual(snapshots[-1]["cash"], portfolio["cash"])
        from datetime import datetime
        self.assertLessEqual(datetime.fromisoformat(snapshots[-1]["created_at"]), datetime.fromisoformat(portfolio["as_of"]))
        other = (await self.request("/portfolio", user="bob")).json()
        self.assertEqual(other["cash"], 10000)
        self.assertEqual(other["open_positions"], [])

    async def test_hold_and_sell_have_accurate_no_execution_reasons_and_saved_history(self):
        for action in ["HOLD", "SELL"]:
            self.decision["action"] = action
            response = await self.request("/paper/run-once", "POST")
            self.assertEqual(response.status_code, 200)
            result = response.json()
            self.assertFalse(result["executed"])
            self.assertEqual(result["decision"]["action"], action)
            if action == "HOLD":
                self.assertNotIn("not enabled", result["reason"])
            else:
                self.assertIn("SELL execution is not enabled", result["reason"])
        self.assertFalse(self.trades)
        self.assertEqual(len([row for table, row in self.writes if table == "portfolio_history"]), 2)

    async def test_failed_ledger_insert_never_reports_success_or_changes_balance(self):
        self.fail_table = "paper_trade_logs"
        response = await self.request("/paper/run-once", "POST")
        self.assertEqual(response.status_code, 503)
        self.assertIn("could not be confirmed", response.json()["detail"])
        self.assertNotIn("sensitive", response.text)
        self.assertFalse(self.trades)
        self.assertEqual((await self.request("/portfolio")).json()["cash"], 10000)
        self.assertFalse([row for table, row in self.writes if table == "ai_signals"])

    async def test_auxiliary_failure_after_saved_buy_preserves_execution_result(self):
        self.fail_table = "ai_memories"
        response = await self.request("/paper/run-once", "POST")
        self.assertTrue(response.json()["executed"])
        self.assertIn("AI memory could not be saved.", response.json()["warnings"])
        self.assertEqual(len(self.trades), 1)

    async def test_invalid_decisions_and_quantity_rounding_cannot_evade_risk_limits(self):
        for update in ({"confidence": 50}, {"risk_score": 80}, {"price": float("nan")}, {"position_size_gbp": -1}, {"risk_score": None}):
            with self.subTest(update=update):
                original = self.decision.copy()
                self.decision.update(update)
                # Non-finite JSON cannot leave the decision engine; exercise executor directly.
                auth._user_tokens[ALICE] = "alice-token"
                result = await main.execute_paper_decision(ALICE, self.decision)
                self.assertFalse(result["executed"])
                self.decision = original
        self.decision.update(price=33333.33, position_size_gbp=100)
        result = (await self.request("/paper/run-once", "POST")).json()
        self.assertTrue(result["executed"])
        self.assertLessEqual(result["trade"]["value_gbp"], 100)

    async def test_daily_loss_is_reconstructed_per_user_and_blocks_buy(self):
        from datetime import datetime, timezone
        today = datetime.now(timezone.utc).date().isoformat()
        for side, price, hour in [("buy", 1000, "01"), ("sell", 700, "02")]:
            self.trades.append({"id": str(uuid4()), "user_id": ALICE, "symbol": "BTC-GBP", "side": side, "quantity": 1, "price": price, "status": "filled", "created_at": f"{today}T{hour}:00:00Z"})
        result = (await self.request("/paper/run-once", "POST")).json()
        self.assertFalse(result["executed"])
        self.assertIn("Daily loss", result["reason"])
        other = (await self.request("/paper/run-once", "POST", user="bob")).json()
        self.assertTrue(other["executed"])

    async def test_health_config_emergency_and_paper_only_guards(self):
        self.assertEqual((await self.client.get("/health")).json()["status"], "healthy")
        with patch.object(settings, "supabase_url", ""):
            self.assertEqual((await self.client.get("/health")).status_code, 503)
        self.assertEqual((await self.request("/autotrader/emergency-stop", "POST")).status_code, 200)
        self.assertEqual((await self.request("/autotrader/start", "POST")).status_code, 409)
        self.assertFalse((await self.request("/paper/run-once", "POST")).json()["executed"])
        self.assertFalse((await self.request("/autotrader/status", user="bob")).json()["emergency_stop"])
        await self.request("/autotrader/reset-emergency-stop", "POST")
        with patch.object(settings, "paper_trading", False):
            self.assertFalse((await self.request("/paper/run-once", "POST")).json()["executed"])
            self.assertEqual((await self.request("/autotrader/start", "POST")).status_code, 409)
        self.assertFalse(self.trades)

    async def test_display_cash_rounding_cannot_overspend_the_ledger(self):
        self.trades.append({"id": str(uuid4()), "user_id": ALICE, "symbol": "BTC-GBP", "side": "buy", "quantity": 1, "price": 9999.995, "status": "filled", "created_at": "2026-01-01T00:00:00Z"})
        self.decision["price"] = 1
        response = await self.request("/paper/run-once", "POST")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["executed"])
        self.assertLessEqual(response.json()["trade"]["value_gbp"], 0.00500001)
        self.assertEqual((await self.request("/portfolio")).status_code, 200)

    async def test_legacy_entrypoint_is_the_same_authenticated_application(self):
        from app.main import app
        self.assertIs(app, main.app)
        self.assertEqual((await self.request("/paper/order", "POST")).status_code, 404)

    async def test_concurrent_manual_requests_cannot_spend_the_same_cash(self):
        import asyncio
        self.trades.append({"id": str(uuid4()), "user_id": ALICE, "symbol": "BTC-GBP", "side": "buy", "quantity": 1, "price": 9850, "status": "filled", "created_at": "2026-01-01T00:00:00Z"})
        self.decision.update(price=1, position_size_gbp=100)
        responses = await asyncio.gather(self.request("/paper/run-once", "POST"), self.request("/paper/run-once", "POST"))
        self.assertTrue(all(response.status_code == 200 and response.json()["executed"] for response in responses))
        self.assertEqual(sum(response.json()["trade"]["value_gbp"] for response in responses), 150)
        self.assertEqual((await self.request("/portfolio")).json()["cash"], 0)
