"""Coinbase Advanced Trade adapter. Disabled unless explicitly enabled.

Safety rails copied from the owner-only pilot:
- preview, then submit
- idempotent client order ids
- persisted kill switch (default stopped)
- limit IOC on BTC/ETH/SOL-GBP
- key must be view+trade, transfer refused
- hard per-order and exposure caps
"""

from __future__ import annotations

import os
import secrets
import time
from dataclasses import dataclass
from typing import Any, Callable
from uuid import uuid4

import jwt
import requests
from cryptography.hazmat.primitives import serialization

from engine_state import STATE, EngineStateStore

API_HOST = "api.coinbase.com"
API_BASE = f"https://{API_HOST}"
ALLOWED_PRODUCTS = {"BTC-GBP", "ETH-GBP", "SOL-GBP"}
HttpClient = Callable[..., Any]


class LiveTradingDisabled(RuntimeError):
    """Raised when live trading is not explicitly enabled."""


class LiveTradingRefused(RuntimeError):
    """Raised when a safety check fails closed."""


def _env_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes"}


def live_trading_configured() -> bool:
    return (
        _env_flag("LIVE_TRADING_ENABLED")
        and bool(os.getenv("COINBASE_API_KEY_NAME", "").strip())
        and bool(os.getenv("COINBASE_API_PRIVATE_KEY", "").strip())
    )


def _normalise_pem(raw: str) -> str:
    value = raw.strip().replace("\\n", "\n")
    return value


def build_jwt(method: str, path: str, key_name: str, private_key_pem: str) -> str:
    now = int(time.time())
    private_key = serialization.load_pem_private_key(
        _normalise_pem(private_key_pem).encode("utf-8"),
        password=None,
    )
    payload = {
        "sub": key_name,
        "iss": "cdp",
        "nbf": now,
        "exp": now + 120,
        "uri": f"{method} {API_HOST}{path}",
    }
    return jwt.encode(
        payload,
        private_key,
        algorithm="ES256",
        headers={"kid": key_name, "nonce": secrets.token_hex()},
    )


@dataclass
class OrderCaps:
    max_order_gbp: float = 10.0
    max_exposure_gbp: float = 10.0


class CoinbaseAdvancedAdapter:
    def __init__(
        self,
        store: EngineStateStore | None = None,
        http: HttpClient | None = None,
        key_name: str | None = None,
        private_key: str | None = None,
        caps: OrderCaps | None = None,
    ) -> None:
        self.store = store or STATE
        self.http = http or requests
        self.key_name = key_name if key_name is not None else os.getenv("COINBASE_API_KEY_NAME", "")
        self.private_key = (
            private_key if private_key is not None else os.getenv("COINBASE_API_PRIVATE_KEY", "")
        )
        self.caps = caps or OrderCaps(
            max_order_gbp=float(os.getenv("MAX_ORDER_GBP", "10")),
            max_exposure_gbp=float(os.getenv("MAX_EXPOSURE_GBP", "10")),
        )
        self.permissions_checked = False

    @property
    def enabled(self) -> bool:
        return live_trading_configured() or (
            _env_flag("LIVE_TRADING_ENABLED") and bool(self.key_name) and bool(self.private_key)
        )

    def _require_enabled(self) -> None:
        if not _env_flag("LIVE_TRADING_ENABLED"):
            raise LiveTradingDisabled("LIVE_TRADING_ENABLED is not true.")
        if not self.key_name or not self.private_key:
            raise LiveTradingDisabled("Coinbase key name or private key is missing.")
        if self.store.kill_switch_active():
            raise LiveTradingRefused("Kill switch is active.")

    def _headers(self, method: str, path: str) -> dict[str, str]:
        token = build_jwt(method, path, self.key_name, self.private_key)
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    def _request(self, method: str, path: str, body: dict | None = None) -> dict[str, Any]:
        url = f"{API_BASE}{path}"
        headers = self._headers(method, path)
        if method == "GET":
            response = self.http.get(url, headers=headers, timeout=15)
        else:
            response = self.http.post(url, headers=headers, json=body or {}, timeout=15)
        if getattr(response, "status_code", 500) >= 400:
            raise LiveTradingRefused(
                f"Coinbase {method} {path} failed: {getattr(response, 'text', '')[:200]}"
            )
        payload = response.json()
        if not isinstance(payload, dict):
            raise LiveTradingRefused("Coinbase returned a non-object payload.")
        return payload

    def verify_permissions(self) -> dict[str, Any]:
        self._require_enabled()
        payload = self._request("GET", "/api/v3/brokerage/key_permissions")
        can_view = bool(payload.get("can_view"))
        can_trade = bool(payload.get("can_trade"))
        can_transfer = bool(payload.get("can_transfer"))
        self.store.audit("key_permissions", payload)
        if not can_view or not can_trade:
            raise LiveTradingRefused("API key must have Read and Trade permissions.")
        if can_transfer:
            raise LiveTradingRefused("API key has transfer permission; refusing to start.")
        self.permissions_checked = True
        return payload

    def preview_limit_ioc(
        self,
        product_id: str,
        side: str,
        base_size: str,
        limit_price: str,
    ) -> dict[str, Any]:
        self._require_enabled()
        product = product_id.upper()
        if product not in ALLOWED_PRODUCTS:
            raise LiveTradingRefused(f"Product {product} is not allowed.")
        body = {
            "product_id": product,
            "side": side.upper(),
            "order_configuration": {
                "sor_limit_ioc": {
                    "base_size": str(base_size),
                    "limit_price": str(limit_price),
                }
            },
        }
        preview = self._request("POST", "/api/v3/brokerage/orders/preview", body)
        self.store.audit("order_preview", {"request": body, "preview": preview})
        return preview

    def submit_limit_ioc(
        self,
        product_id: str,
        side: str,
        base_size: str,
        limit_price: str,
        intent_id: str | None = None,
        quote_value_gbp: float | None = None,
        current_exposure_gbp: float = 0.0,
    ) -> dict[str, Any]:
        self._require_enabled()
        if not self.permissions_checked:
            self.verify_permissions()

        product = product_id.upper()
        side_u = side.upper()
        if product not in ALLOWED_PRODUCTS:
            raise LiveTradingRefused(f"Product {product} is not allowed.")
        value = float(quote_value_gbp if quote_value_gbp is not None else float(base_size) * float(limit_price))
        if value <= 0 or value > self.caps.max_order_gbp:
            raise LiveTradingRefused("Order exceeds the per-order cap.")
        if side_u == "BUY" and current_exposure_gbp + value > self.caps.max_exposure_gbp:
            raise LiveTradingRefused("Order exceeds the total exposure cap.")

        intent_id = intent_id or str(uuid4())
        existing = self.store.get_intent(intent_id)
        if existing and existing.get("status") in {"submitted", "filled"}:
            self.store.audit("order_duplicate_blocked", {"intent_id": intent_id})
            return {"duplicate": True, "intent": existing}

        preview = self.preview_limit_ioc(product, side_u, base_size, limit_price)
        if preview.get("errs"):
            raise LiveTradingRefused(f"Preview rejected the order: {preview.get('errs')}")

        intent = {
            "intent_id": intent_id,
            "client_order_id": intent_id,
            "product_id": product,
            "side": side_u,
            "base_size": str(base_size),
            "limit_price": str(limit_price),
            "status": "previewed",
            "preview": preview,
        }
        stored = self.store.upsert_intent(intent)
        if stored.get("status") in {"submitted", "filled"}:
            return {"duplicate": True, "intent": stored}

        body = {
            "client_order_id": intent_id,
            "product_id": product,
            "side": side_u,
            "order_configuration": {
                "sor_limit_ioc": {
                    "base_size": str(base_size),
                    "limit_price": str(limit_price),
                }
            },
        }
        result = self._request("POST", "/api/v3/brokerage/orders", body)
        self.store.mark_intent(intent_id, "submitted", {"submit_result": result})
        self.store.audit("order_submit", {"intent_id": intent_id, "result": result})
        return {"duplicate": False, "intent_id": intent_id, "preview": preview, "result": result}

    def preview_limit_post_only(
        self,
        product_id: str,
        side: str,
        base_size: str,
        limit_price: str,
    ) -> dict[str, Any]:
        self._require_enabled()
        product = product_id.upper()
        if product not in ALLOWED_PRODUCTS:
            raise LiveTradingRefused(f"Product {product} is not allowed.")
        body = {
            "product_id": product,
            "side": side.upper(),
            "order_configuration": {
                "limit_limit_gtc": {
                    "base_size": str(base_size),
                    "limit_price": str(limit_price),
                    "post_only": True,
                }
            },
        }
        preview = self._request("POST", "/api/v3/brokerage/orders/preview", body)
        self.store.audit("order_preview_post_only", {"request": body, "preview": preview})
        return preview

    def submit_limit_post_only(
        self,
        product_id: str,
        side: str,
        base_size: str,
        limit_price: str,
        intent_id: str | None = None,
        quote_value_gbp: float | None = None,
        current_exposure_gbp: float = 0.0,
    ) -> dict[str, Any]:
        self._require_enabled()
        if not self.permissions_checked:
            self.verify_permissions()

        product = product_id.upper()
        side_u = side.upper()
        if product not in ALLOWED_PRODUCTS:
            raise LiveTradingRefused(f"Product {product} is not allowed.")
        value = float(quote_value_gbp if quote_value_gbp is not None else float(base_size) * float(limit_price))
        if value <= 0 or value > self.caps.max_order_gbp:
            raise LiveTradingRefused("Order exceeds the per-order cap.")
        if side_u == "BUY" and current_exposure_gbp + value > self.caps.max_exposure_gbp:
            raise LiveTradingRefused("Order exceeds the total exposure cap.")

        intent_id = intent_id or str(uuid4())
        existing = self.store.get_intent(intent_id)
        if existing and existing.get("status") in {"submitted", "filled"}:
            self.store.audit("order_duplicate_blocked", {"intent_id": intent_id})
            return {"duplicate": True, "intent": existing}

        preview = self.preview_limit_post_only(product, side_u, base_size, limit_price)
        if preview.get("errs"):
            raise LiveTradingRefused(f"Preview rejected the post-only order: {preview.get('errs')}")

        intent = {
            "intent_id": intent_id,
            "client_order_id": intent_id,
            "product_id": product,
            "side": side_u,
            "base_size": str(base_size),
            "limit_price": str(limit_price),
            "status": "previewed",
            "post_only": True,
            "preview": preview,
        }
        stored = self.store.upsert_intent(intent)
        if stored.get("status") in {"submitted", "filled"}:
            return {"duplicate": True, "intent": stored}

        body = {
            "client_order_id": intent_id,
            "product_id": product,
            "side": side_u,
            "order_configuration": {
                "limit_limit_gtc": {
                    "base_size": str(base_size),
                    "limit_price": str(limit_price),
                    "post_only": True,
                }
            },
        }
        result = self._request("POST", "/api/v3/brokerage/orders", body)
        self.store.mark_intent(intent_id, "submitted", {"submit_result": result})
        self.store.audit("order_submit_post_only", {"intent_id": intent_id, "result": result})
        return {"duplicate": False, "intent_id": intent_id, "preview": preview, "result": result}

    def list_fills(self, product_id: str | None = None) -> dict[str, Any]:
        self._require_enabled()
        path = "/api/v3/brokerage/orders/historical/fills"
        payload = self._request("GET", path)
        self.store.audit("reconcile_fills", {"product_id": product_id, "count": len(payload.get("fills", []))})
        return payload

    def reconcile(self) -> dict[str, Any]:
        fills = self.list_fills()
        positions: dict[str, float] = {}
        for fill in fills.get("fills", []):
            product = str(fill.get("product_id") or "")
            side = str(fill.get("side") or "").upper()
            size = float(fill.get("size") or 0)
            if not product or size <= 0:
                continue
            signed = size if side == "BUY" else -size
            positions[product] = positions.get(product, 0.0) + signed
        self.store.set_positions(positions)
        return {"positions": positions, "fills": fills.get("fills", [])}
