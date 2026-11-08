from datetime import datetime, timezone
import unittest
from unittest.mock import patch

import httpx

from portfolio_service import PortfolioDataError, PortfolioService, PriceUnavailable, SupabaseTradeLoader


class PortfolioRegressions(unittest.TestCase):
    def trade(self, side="buy", quantity=0.01, price=1000, **changes):
        return {"id": "1", "symbol": "BTC-GBP", "side": side, "quantity": quantity, "price": price, "status": "filled", "created_at": "2026-01-01T10:00:00Z", **changes}

    def summary(self, trades, price=1000, starting=5000):
        return PortfolioService(starting, lambda: trades, lambda _: price).get_summary()

    def test_empty_account_uses_configured_balance(self):
        result = self.summary([])
        self.assertEqual(result["portfolio_value"], 5000)
        self.assertEqual(result["cash"], 5000)
        self.assertEqual(result["total_pnl"], 0)
        self.assertEqual(result["return_percent"], 0)

    def test_all_filled_trades_count_not_only_recent_ten(self):
        trades = [self.trade(id=str(i)) for i in range(120)]
        result = self.summary(trades, price=1100)
        self.assertEqual(result["trade_count"], 120)
        self.assertEqual(result["cash"], 3800)
        self.assertEqual(result["invested"], 1200)
        self.assertEqual(result["market_value"], 1320)
        self.assertEqual(result["portfolio_value"], 5120)
        self.assertEqual(result["return_percent"], 2.4)

    def test_sell_removes_average_cost_rather_than_sale_proceeds(self):
        trades = [self.trade(quantity=1, price=100), self.trade(id="2", quantity=1, price=200, created_at="2026-01-02T00:00:00Z"), self.trade("sell", 1, 250, id="3", created_at="2026-01-03T00:00:00Z")]
        result = self.summary(trades, 200)
        self.assertEqual(result["invested"], 150)
        self.assertEqual(result["realised_pnl"], 100)
        self.assertEqual(result["unrealised_pnl"], 50)
        self.assertEqual(result["total_pnl"], 150)

    def test_unfilled_rows_do_not_change_cash_or_positions(self):
        result = self.summary([self.trade(status=status) for status in ("rejected", "pending", "cancelled")])
        self.assertEqual(result["portfolio_value"], 5000)
        self.assertEqual(result["trade_count"], 0)

    def test_nonfinite_filled_rows_and_overselling_fail_instead_of_fabricating_equity(self):
        for trades in ([self.trade(quantity=float("nan"))], [self.trade(price=float("inf"))], [self.trade(price="invalid")], [self.trade("sell", 1, 100)], [self.trade(quantity=10, price=1000)]):
            with self.subTest(trades=trades), self.assertRaises(PortfolioDataError):
                self.summary(trades)

    def test_unavailable_held_asset_does_not_fall_back_to_cost_or_zero(self):
        for price in (0, float("nan"), float("inf")):
            with self.subTest(price=price), self.assertRaises(PriceUnavailable):
                self.summary([self.trade()], price)
        result = self.summary([], 0)
        self.assertEqual(result["portfolio_value"], 5000)
        self.assertIsNone(result["btc_price"])

    def test_same_quote_used_for_position_and_btc_summary(self):
        quotes = iter([1100, 9999])
        result = PortfolioService(5000, lambda: [self.trade()], lambda _: next(quotes)).get_summary()
        self.assertEqual(result["btc_price"], 1100)
        self.assertEqual(result["open_positions"][0]["live_price"], 1100)

    def test_dates_sort_by_instant_and_daily_loss_is_utc(self):
        today = datetime.now(timezone.utc).date().isoformat()
        trades = [self.trade("sell", 1, 100, id="2", created_at=f"{today}T11:00:00+01:00"), self.trade(quantity=1, price=400, created_at=f"{today}T09:30:00Z")]
        result = self.summary(trades)
        self.assertEqual(result["daily_realised_pnl"], -300)
        self.assertEqual(result["invested"], 0)

    def test_loader_uses_rls_token_owner_filter_and_paginates_even_under_a_lower_server_cap(self):
        calls = []
        real_client = httpx.Client
        def handle(request):
            calls.append(request)
            self.assertEqual(request.headers["Authorization"], "Bearer user-jwt")
            self.assertEqual(request.url.params["user_id"], "eq.alice")
            offset = int(request.url.params["offset"])
            rows = [{"id": str(i), "user_id": "alice"} for i in range(offset, min(offset + 2, 5))]
            return httpx.Response(200, json=rows)
        with patch("portfolio_service.httpx.Client", side_effect=lambda **kwargs: real_client(transport=httpx.MockTransport(handle), **kwargs)):
            result = SupabaseTradeLoader("https://db.example", "server-key", "alice", "user-jwt")()
        self.assertEqual(len(result), 5)
        self.assertEqual([int(call.url.params["offset"]) for call in calls], [0, 2, 4, 5])

    def test_loader_does_not_turn_errors_or_other_users_into_empty_accounts(self):
        real_client = httpx.Client
        for response in (httpx.Response(503, json={"error": "unavailable"}), httpx.Response(200, json={}), httpx.Response(200, json=[{"id": "a", "user_id": "bob"}])):
            with self.subTest(response=response), patch("portfolio_service.httpx.Client", side_effect=lambda **kwargs: real_client(transport=httpx.MockTransport(lambda _: response), **kwargs)):
                with self.assertRaises((httpx.HTTPError, PortfolioDataError)):
                    SupabaseTradeLoader("https://db.example", "key", "alice", "jwt")()
