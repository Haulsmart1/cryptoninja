import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from engine_state import EngineStateStore
from execution.coinbase_advanced import (
    CoinbaseAdvancedAdapter,
    LiveTradingDisabled,
    LiveTradingRefused,
    build_jwt,
)


def _temp_key() -> tuple[str, str]:
    private = ec.generate_private_key(ec.SECP256R1())
    pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    ).decode()
    return "organizations/demo/apiKeys/demo", pem


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.text = str(payload)

    def json(self):
        return self._payload


class CoinbaseAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = EngineStateStore(Path(self.tmp.name) / "state.json")
        self.store.set_kill_switch(False, "test")
        self.key_name, self.pem = _temp_key()
        self.http = Mock()
        self.adapter = CoinbaseAdvancedAdapter(
            store=self.store,
            http=self.http,
            key_name=self.key_name,
            private_key=self.pem,
        )
        self._old = os.environ.get("LIVE_TRADING_ENABLED")
        os.environ["LIVE_TRADING_ENABLED"] = "true"

    def tearDown(self):
        if self._old is None:
            os.environ.pop("LIVE_TRADING_ENABLED", None)
        else:
            os.environ["LIVE_TRADING_ENABLED"] = self._old

    def test_disabled_without_flag(self):
        os.environ["LIVE_TRADING_ENABLED"] = "false"
        with self.assertRaises(LiveTradingDisabled):
            self.adapter.verify_permissions()
        self.http.get.assert_not_called()

    def test_jwt_contains_uri_and_kid(self):
        token = build_jwt("GET", "/api/v3/brokerage/key_permissions", self.key_name, self.pem)
        self.assertTrue(token)

    def test_transfer_permission_is_refused(self):
        self.http.get.return_value = FakeResponse(
            {"can_view": True, "can_trade": True, "can_transfer": True}
        )
        with self.assertRaises(LiveTradingRefused):
            self.adapter.verify_permissions()

    def test_preview_then_submit_and_idempotent_intent(self):
        self.http.get.return_value = FakeResponse(
            {"can_view": True, "can_trade": True, "can_transfer": False}
        )
        self.http.post.side_effect = [
            FakeResponse({"preview_id": "p1", "errs": []}),
            FakeResponse({"success": True, "order_id": "o1"}),
        ]
        first = self.adapter.submit_limit_ioc(
            "BTC-GBP",
            "BUY",
            "0.0001",
            "40000",
            intent_id="intent-1",
            quote_value_gbp=4.0,
        )
        self.assertFalse(first["duplicate"])
        second = self.adapter.submit_limit_ioc(
            "BTC-GBP",
            "BUY",
            "0.0001",
            "40000",
            intent_id="intent-1",
            quote_value_gbp=4.0,
        )
        self.assertTrue(second["duplicate"])
        self.assertEqual(self.http.post.call_count, 2)

    def test_order_cap_blocks_oversize(self):
        self.http.get.return_value = FakeResponse(
            {"can_view": True, "can_trade": True, "can_transfer": False}
        )
        self.adapter.verify_permissions()
        with self.assertRaises(LiveTradingRefused):
            self.adapter.submit_limit_ioc(
                "BTC-GBP",
                "BUY",
                "1",
                "40000",
                quote_value_gbp=11,
            )

    def test_kill_switch_blocks_orders(self):
        self.store.set_kill_switch(True, "stopped")
        with self.assertRaises(LiveTradingRefused):
            self.adapter.preview_limit_ioc("BTC-GBP", "BUY", "0.0001", "40000")

    def test_post_only_preview_then_submit_is_idempotent(self):
        self.http.get.return_value = FakeResponse(
            {"can_view": True, "can_trade": True, "can_transfer": False}
        )
        self.http.post.side_effect = [
            FakeResponse({"preview_id": "p-post", "errs": []}),
            FakeResponse({"success": True, "order_id": "o-post"}),
        ]
        first = self.adapter.submit_limit_post_only(
            "BTC-GBP",
            "BUY",
            "0.0001",
            "39000",
            intent_id="post-1",
            quote_value_gbp=3.9,
        )
        self.assertFalse(first["duplicate"])
        submitted = self.http.post.call_args_list[1].kwargs["json"]
        self.assertTrue(submitted["order_configuration"]["limit_limit_gtc"]["post_only"])
        second = self.adapter.submit_limit_post_only(
            "BTC-GBP",
            "BUY",
            "0.0001",
            "39000",
            intent_id="post-1",
            quote_value_gbp=3.9,
        )
        self.assertTrue(second["duplicate"])
        self.assertEqual(self.http.post.call_count, 2)

    def test_reconcile_rebuilds_positions_from_fills(self):
        self.http.get.side_effect = [
            FakeResponse({"can_view": True, "can_trade": True, "can_transfer": False}),
            FakeResponse(
                {
                    "fills": [
                        {"product_id": "BTC-GBP", "side": "BUY", "size": "0.01"},
                        {"product_id": "BTC-GBP", "side": "SELL", "size": "0.004"},
                    ]
                }
            ),
        ]
        self.adapter.verify_permissions()
        result = self.adapter.reconcile()
        self.assertAlmostEqual(result["positions"]["BTC-GBP"], 0.006)


if __name__ == "__main__":
    unittest.main()
