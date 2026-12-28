import os
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from isolation import IsolationError, assert_engine_qa_configuration
from ledger import restore_broker
from paper_broker import PaperBroker


BETA_ENV = {
    "SUPABASE_URL": "https://runttiathywsxocuzwow.supabase.co",
    "SUPABASE_SERVICE_KEY": "qa-service-placeholder",
}


class IsolationTests(unittest.TestCase):
    def test_production_supabase_and_missing_key_fail_closed(self):
        with self.assertRaises(IsolationError):
            assert_engine_qa_configuration(
                "https://ksfwqanjkxuxfuusodko.supabase.co",
                "qa-service-placeholder",
                {},
            )
        with self.assertRaises(IsolationError):
            assert_engine_qa_configuration(
                "https://runttiathywsxocuzwow.supabase.co",
                "",
                {},
            )

    def test_exchange_credentials_are_refused(self):
        with self.assertRaises(IsolationError):
            assert_engine_qa_configuration(
                BETA_ENV["SUPABASE_URL"],
                BETA_ENV["SUPABASE_SERVICE_KEY"],
                {"COINBASE_API_KEY": "present"},
            )


class DurableLedgerTests(unittest.TestCase):
    def test_restart_restores_cash_and_history_from_saved_fills(self):
        saved = [
            {
                "engine_trade_id": "fill-1",
                "symbol": "BTC-GBP",
                "side": "buy",
                "quantity": 0.00002,
                "price": 50_000,
                "status": "filled_paper",
                "reason": "Saved paper fill.",
                "created_at": "2026-12-28T10:00:00Z",
            }
        ]

        restored = restore_broker(saved, 10, 1)
        self.assertEqual(restored.cash_gbp, 9)
        self.assertEqual(len(restored.trades), 1)
        self.assertEqual(restored.positions["BTC-GBP"], 0.00002)

        restarted = restore_broker(saved, 10, 1)
        self.assertEqual(restarted.cash_gbp, 9)
        self.assertEqual(restarted.trades[0].id, "fill-1")


class PaperOrderApiTests(unittest.TestCase):
    def setUp(self):
        self.store = {"user-a": [], "user-b": []}
        self.price = 50_000.0

        def load_trades(user_id):
            return list(self.store[user_id])

        def portfolio(user_id):
            broker = restore_broker(self.store[user_id], 10, 1)
            return {
                "cash": broker.cash_gbp,
                "invested": 10 - broker.cash_gbp,
                "market_value": 0,
                "portfolio_value": broker.cash_gbp,
                "unrealized_pnl": 0,
                "total_pnl": broker.cash_gbp - 10,
                "return_percent": 0,
                "btc_price": self.price,
            }

        async def save_trade(user_id, trade, cash_gbp):
            row = {
                **trade,
                "engine_trade_id": trade["id"],
                "cash_gbp": cash_gbp,
                "user_id": user_id,
            }
            self.store[user_id].append(row)
            return row

        self.patches = [
            patch.dict(os.environ, BETA_ENV, clear=False),
            patch("main.qa_ready", lambda: None),
            patch("main._load_user_trades", load_trades),
            patch("main.get_portfolio_summary", portfolio),
            patch("main.get_btc_price", lambda: self.price),
            patch("main.logger.log_paper_trade", AsyncMock(side_effect=save_trade)),
            patch("main.logger.log_portfolio_snapshot", AsyncMock()),
        ]
        for item in self.patches:
            item.start()

        import main
        from config import settings

        settings.supabase_url = BETA_ENV["SUPABASE_URL"]
        settings.supabase_service_key = BETA_ENV["SUPABASE_SERVICE_KEY"]
        main.app.dependency_overrides[main.require_user_id] = lambda: "user-a"
        self.client = TestClient(main.app)
        self.main = main

    def tearDown(self):
        self.main.app.dependency_overrides.clear()
        for item in reversed(self.patches):
            item.stop()

    def test_one_pound_fill_leaves_nine_pounds_after_reload(self):
        response = self.client.post(
            "/paper/order",
            json={"symbol": "BTC-GBP", "side": "buy", "amount_gbp": 1},
            headers={"Authorization": "Bearer synthetic"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertTrue(body["executed"])
        self.assertEqual(body["trade"]["status"], "filled_paper")
        self.assertEqual(body["cash_gbp"], 9)
        self.assertEqual(len(self.store["user-a"]), 1)

        history = self.client.get(
            "/paper/history",
            headers={"Authorization": "Bearer synthetic"},
        )
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.json()["cash_gbp"], 9)
        self.assertEqual(len(history.json()["trades"]), 1)

        restarted = restore_broker(self.store["user-a"], 10, 1)
        self.assertEqual(restarted.cash_gbp, 9)

    def test_oversize_and_invalid_orders_do_not_change_the_ledger(self):
        for payload in (
            {"symbol": "BTC-GBP", "side": "buy", "amount_gbp": 1.01},
            {"symbol": "BTC-GBP", "side": "buy", "amount_gbp": 0},
            {"symbol": "BTC-GBP", "side": "hold", "amount_gbp": 1},
            {"symbol": "ETH-GBP", "side": "buy", "amount_gbp": 1},
        ):
            response = self.client.post(
                "/paper/order",
                json=payload,
                headers={"Authorization": "Bearer synthetic"},
            )
            self.assertEqual(response.status_code, 400, payload)
            self.assertEqual(self.store["user-a"], [])

    def test_client_supplied_user_id_is_rejected(self):
        response = self.client.post(
            "/paper/order",
            json={
                "symbol": "BTC-GBP",
                "side": "buy",
                "amount_gbp": 1,
                "user_id": "user-b",
            },
            headers={"Authorization": "Bearer synthetic"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.store["user-a"], [])
        self.assertEqual(self.store["user-b"], [])

    def test_failed_ledger_write_does_not_keep_an_unsaved_fill(self):
        self.main.logger.log_paper_trade = AsyncMock(
            side_effect=RuntimeError("write failed")
        )
        response = self.client.post(
            "/paper/order",
            json={"symbol": "BTC-GBP", "side": "buy", "amount_gbp": 1},
            headers={"Authorization": "Bearer synthetic"},
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.store["user-a"], [])
        restored = restore_broker(self.store["user-a"], 10, 1)
        self.assertEqual(restored.cash_gbp, 10)

    def test_cross_account_history_stays_isolated(self):
        self.store["user-a"].append(
            {
                "engine_trade_id": "a-fill",
                "symbol": "BTC-GBP",
                "side": "buy",
                "quantity": 0.00002,
                "price": 50_000,
                "status": "filled_paper",
                "reason": "A",
                "created_at": "2026-12-28T10:00:00Z",
                "user_id": "user-a",
            }
        )
        self.main.app.dependency_overrides[self.main.require_user_id] = (
            lambda: "user-b"
        )
        history = self.client.get(
            "/paper/history",
            headers={"Authorization": "Bearer synthetic"},
        )
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.json()["trades"], [])
        self.assertEqual(history.json()["cash_gbp"], 10)


class PaperOnlyBrokerTests(unittest.TestCase):
    def test_existing_one_pound_contract_still_holds(self):
        broker = PaperBroker(starting_balance_gbp=10)
        trade = broker.execute_trade(
            symbol="BTC-GBP",
            side="buy",
            quantity=0.00002,
            price=50_000,
            reason="Deterministic review simulation.",
        )
        self.assertEqual(trade.status, "filled_paper")
        self.assertEqual(broker.cash_gbp, 9)
