"""Loopback-only integration fixture. Never imports production credentials or data.

Runs the real trading engine against a tiny in-memory Supabase API fixture.
Prices/analyses in this process are deterministic TEST FIXTURES, not app fallbacks.
"""
import base64
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

# The harness explicitly discards any inherited connection values.
os.environ.update(SUPABASE_URL="http://127.0.0.1:4100", SUPABASE_SERVICE_KEY="integration-test-key", PAPER_TRADING="true", STARTING_BALANCE_GBP="10000")
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "services/trading-engine"))
ALICE = "00000000-0000-0000-0000-000000000001"
BOB = "00000000-0000-0000-0000-000000000002"
state = {"action": "HOLD", "delay": 0, "fail_table": None, "health_error": False, "rows": {"paper_trade_logs": [], "portfolio_history": [], "ai_signals": [], "ai_memories": []}}


def token(user):
    encode = lambda value: base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")
    return f'{encode({"alg": "HS256", "typ": "JWT"})}.{encode({"sub": user, "exp": 4102444800, "role": "authenticated"})}.test-signature'


def user_id(headers):
    authorization = headers.get("Authorization", "")
    return next((user for user in (ALICE, BOB) if authorization == f"Bearer {token(user)}"), None)


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def send(self, status, data):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1:3000")
        self.send_header("Access-Control-Allow-Headers", "authorization,apikey,content-type,x-client-info,x-supabase-api-version,prefer,range,range-unit")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_OPTIONS(self):
        self.send(200, {})

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/__test/ready":
            return self.send(200, {"fixture": True})
        if url.path == "/auth/v1/user":
            owner = user_id(self.headers)
            return self.send(200 if owner else 401, {"id": owner, "aud": "authenticated", "role": "authenticated", "email": "test@example.test", "app_metadata": {}, "user_metadata": {}})
        if url.path.startswith("/rest/v1/"):
            owner = user_id(self.headers)
            if not owner:
                return self.send(401, {"message": "Test session required."})
            table = url.path.rsplit("/", 1)[-1]
            if state["fail_table"] == table:
                return self.send(503, {"message": "Fixture storage failure."})
            params = parse_qs(url.query)
            if table == "paper_trade_logs" and state["delay"]:
                time.sleep(state["delay"])
            # Fixture enforces RLS independently of the caller's user_id filter.
            rows = [row for row in state["rows"].get(table, []) if row["user_id"] == owner]
            requested_owner = params.get("user_id", [f"eq.{owner}"])[0]
            rows = [row for row in rows if requested_owner == f'eq.{row["user_id"]}']
            order = params.get("order", ["created_at.asc"])[0]
            rows.sort(key=lambda row: (row["created_at"], row["id"]), reverse="created_at.desc" in order)
            start = int(params.get("offset", [0])[0])
            limit = int(params.get("limit", [1000])[0])
            return self.send(200, rows[start:start + limit])
        self.send(404, {"error": "Unknown fixture route."})

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or "{}")
        url = urlparse(self.path)
        if url.path == "/__test/reset":
            for rows in state["rows"].values():
                rows.clear()
            state.update(action="HOLD", delay=0, fail_table=None, health_error=False)
            return self.send(200, {})
        if url.path == "/__test/settings":
            state.update({key: value for key, value in payload.items() if key in {"action", "delay", "fail_table", "health_error"}})
            return self.send(200, {})
        if url.path == "/__test/session":
            owner = payload.get("user_id", ALICE)
            return self.send(200, {"access_token": token(owner), "refresh_token": "integration-refresh", "token_type": "bearer", "expires_in": 86400, "expires_at": 4102444800, "user": {"id": owner, "aud": "authenticated", "role": "authenticated", "email": "test@example.test", "app_metadata": {}, "user_metadata": {}}})
        if url.path == "/__test/seed-history":
            for owner, base in [(ALICE, 9900), (BOB, 999999)]:
                for i in range(110):
                    state["rows"]["portfolio_history"].append({"id": str(uuid4()), "user_id": owner, "portfolio_value": base + i, "cash": 10000, "invested": 0, "unrealized_pnl": 0, "btc_price": 50000, "created_at": (datetime.now(timezone.utc) - timedelta(minutes=110 - i)).isoformat()})
            return self.send(200, {})
        if url.path.startswith("/rest/v1/"):
            if self.headers.get("Authorization") != "Bearer integration-test-key":
                return self.send(403, {"message": "Server writes only."})
            table = url.path.rsplit("/", 1)[-1]
            if state["fail_table"] == table:
                return self.send(503, {"message": "Fixture storage failure."})
            row = {"id": str(uuid4()), "created_at": datetime.now(timezone.utc).isoformat(), **payload}
            state["rows"][table].append(row)
            return self.send(201, [row])
        self.send(404, {})


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 4100), Fixture)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    import main
    import portfolio
    from decision.engine import _default_engine
    from fastapi.responses import JSONResponse
    import uvicorn

    def analysis_fixture(symbol):
        action = state["action"]
        return {"symbol": symbol, "price": 50000, "sma20": 49500 if action == "BUY" else 50500 if action == "SELL" else 50000, "trend": "Bullish" if action == "BUY" else "Bearish" if action == "SELL" else "Neutral", "confidence": 90 if action != "HOLD" else 55, "momentum": "Strong", "action": action, "reason": "Deterministic integration test fixture."}

    portfolio.get_price = lambda _symbol: 50000
    _default_engine.analyzer = analysis_fixture
    main.analyze_market = analysis_fixture

    @main.app.middleware("http")
    async def test_health(request, call_next):
        if request.url.path == "/health" and state["health_error"]:
            return JSONResponse({"detail": "Fixture engine unavailable."}, status_code=503)
        return await call_next(request)

    uvicorn.run(main.app, host="127.0.0.1", port=8001, log_level="warning")
