import asyncio
from contextlib import asynccontextmanager
from decimal import Decimal, ROUND_DOWN
import math

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from analysis import analyze_market
from auth import require_user_id
from auto_trader import auto_traders
from config import settings
from decision_engine import make_decision
from market_data import MarketDataError, get_btc_price
from paper_broker import PaperBroker
from portfolio import get_portfolio_summary
from portfolio_service import PortfolioDataError, PriceUnavailable
from risk_engine import RiskEngine
from supabase_client import StorageError, SupabaseLogger


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    await auto_traders.shutdown()


app = FastAPI(title=settings.app_name, lifespan=lifespan)
logger = SupabaseLogger(settings.supabase_url, settings.supabase_service_key)
# Deliberately one engine process. Portfolio reads and all execution share an owner lock.
# Multiple workers need a database transaction/lock before deployment (see docs).
execution_locks: dict[str, asyncio.Lock] = {}


def user_lock(user_id: str) -> asyncio.Lock:
    return execution_locks.setdefault(user_id, asyncio.Lock())


@app.exception_handler(httpx.HTTPError)
async def upstream_error(_request: Request, error: httpx.HTTPError):
    if isinstance(error, httpx.HTTPStatusError) and error.response.status_code in {401, 403}:
        return JSONResponse({"detail": "Your session cannot access the portfolio. Please sign in again."}, status_code=401)
    return JSONResponse({"detail": "Portfolio storage is unavailable. No account totals could be confirmed."}, status_code=503)


@app.exception_handler(PortfolioDataError)
@app.exception_handler(PriceUnavailable)
@app.exception_handler(MarketDataError)
async def data_error(_request: Request, error: RuntimeError):
    return JSONResponse({"detail": str(error)}, status_code=503)


@app.exception_handler(StorageError)
async def storage_error(_request: Request, _error: StorageError):
    return JSONResponse({"detail": "Paper trade persistence could not be confirmed. Refresh trade history before retrying."}, status_code=503)


@app.get("/")
def root():
    return {"name": settings.app_name, "environment": settings.environment, "paper_trading": settings.paper_trading, "status": "online"}


@app.get("/health")
def health():
    configured = bool(settings.supabase_url and settings.supabase_service_key)
    data = {"status": "healthy" if configured else "degraded", "paper_trading": settings.paper_trading,
            "storage": "configured" if configured else "unconfigured",
            "max_trade_size_gbp": settings.max_trade_size_gbp, "max_daily_loss_gbp": settings.max_daily_loss_gbp}
    return JSONResponse(data, status_code=200 if configured else 503)


@app.get("/market/btc")
def market_btc():
    return {"symbol": "BTC-GBP", "price": get_btc_price()}


@app.get("/analysis/{symbol}")
def analysis(symbol: str):
    try:
        return analyze_market(symbol.upper())
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@app.get("/decision/{symbol}")
def decision(symbol: str):
    try:
        return make_decision(symbol.upper())
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@app.get("/portfolio")
async def portfolio(user_id: str = Depends(require_user_id)):
    async with user_lock(user_id):
        return await run_in_threadpool(get_portfolio_summary, user_id)


async def record_outcome(user_id: str, decision_data: dict, before: dict, after: dict | None, executed: bool, reason: str) -> list[str]:
    try:
        confidence = float(decision_data.get("confidence", 0))
        confidence = int(max(0, min(confidence, 100))) if math.isfinite(confidence) else 0
    except (TypeError, ValueError):
        confidence = 0
    signal = {"symbol": decision_data["symbol"], "side": decision_data["action"].lower(),
              "confidence": confidence, "reason": reason}
    warnings = []
    operations = [
        ("AI signal could not be saved.", lambda: logger.log_ai_signal(user_id, signal, executed)),
        ("AI memory could not be saved.", lambda: logger.log_ai_memory(user_id, decision_data, before, executed)),
    ]
    if after is not None:
        operations.append(("Portfolio snapshot could not be saved.", lambda: logger.log_portfolio_snapshot(user_id, after)))
    for warning, operation in operations:
        try:
            await operation()
        except (StorageError, httpx.HTTPError, ValueError):
            warnings.append(warning)
    return warnings


async def execute_paper_decision(user_id: str, decision_data: dict, *, automated: bool = False) -> dict:
    async with user_lock(user_id):
        trader = auto_traders.get(user_id)
        action = str(decision_data.get("action", "HOLD")).upper()
        decision_data = {**decision_data, "action": action}
        if action not in {"HOLD", "BUY", "SELL"} or not decision_data.get("symbol"):
            raise HTTPException(502, "Invalid trading decision.")
        if trader.emergency_stop:
            return {"executed": False, "reason": "Emergency stop is active.", "decision": decision_data}
        if not settings.paper_trading:
            return {"executed": False, "reason": "Paper trading is disabled.", "decision": decision_data}
        if automated and not trader.enabled:
            return {"executed": False, "reason": "Auto trader is stopped.", "decision": decision_data}
        before = await run_in_threadpool(get_portfolio_summary, user_id)
        explanation = decision_data.get("reason") or "; ".join(str(reason) for reason in decision_data.get("reasons", []) if reason)
        reason = ""
        if action == "HOLD":
            reason = f"No paper trade executed. {explanation or 'The signal did not qualify.'}"
        elif action == "SELL":
            reason = f"SELL signal observed. Paper SELL execution is not enabled; no trade executed. {explanation}".strip()
        else:
            try:
                price, size, confidence, risk = (float(decision_data.get(key, math.nan)) for key in ("price", "position_size_gbp", "confidence", "risk_score"))
            except (TypeError, ValueError):
                price = size = confidence = risk = math.nan
            if not all(math.isfinite(number) for number in (price, size, confidence, risk)) or price <= 0 or size <= 0:
                reason = "Invalid price, position size or decision metrics; no trade executed."
            elif confidence < trader.min_confidence or confidence > 100 or risk < 0 or risk > trader.max_risk_score:
                reason = "BUY signal did not meet confidence and risk limits; no trade executed."
            elif before["available_cash_gbp"] <= 0:
                reason = "Insufficient paper cash."
            else:
                value = min(size, before["available_cash_gbp"], settings.max_trade_size_gbp)
                risk_result = RiskEngine(settings.max_trade_size_gbp, settings.max_daily_loss_gbp).check_trade(value, before["daily_realised_pnl"])
                if not risk_result.allowed:
                    reason = risk_result.reason
        if reason:
            warnings = await record_outcome(user_id, decision_data, before, before, False, reason)
            return {"executed": False, "reason": reason, "decision": decision_data, "warnings": warnings}

        # Round DOWN, so quantity precision cannot overspend cash or exceed the cap.
        quantity = float((Decimal(str(value)) / Decimal(str(price))).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN))
        if quantity * price > value:
            quantity = float(Decimal(str(quantity)) - Decimal("0.00000001"))
        if quantity <= 0:
            return {"executed": False, "reason": "Position size is below paper quantity precision.", "decision": decision_data}
        warnings = []
        try:
            await logger.log_portfolio_snapshot(user_id, before)
        except (StorageError, httpx.HTTPError, ValueError):
            warnings.append("Starting portfolio snapshot could not be saved.")
        # Stops can arrive while portfolio/market/storage requests are in progress.
        if trader.emergency_stop or (automated and not trader.enabled):
            return {"executed": False, "reason": "Execution stopped before submission.", "decision": decision_data, "warnings": warnings}
        broker = PaperBroker(before["available_cash_gbp"])
        trade = broker.execute_trade(decision_data["symbol"], "buy", quantity, price, explanation)
        # This is the durable commit. Never report execution before it is acknowledged.
        await logger.log_paper_trade(user_id, trade.__dict__, broker.cash_gbp)
        try:
            after = await run_in_threadpool(get_portfolio_summary, user_id)
        except (httpx.HTTPError, PortfolioDataError, PriceUnavailable, HTTPException):
            after = None
            warnings.append("Paper BUY was saved, but the portfolio could not be refreshed.")
        warnings += await record_outcome(user_id, decision_data, before, after, True, explanation)
        return {"executed": True, "reason": "Paper BUY executed and saved.", "decision": decision_data,
                "trade": trade.__dict__, "cash_gbp": round(broker.cash_gbp, 2), "warnings": warnings}


@app.post("/paper/run-once")
async def run_paper_once(user_id: str = Depends(require_user_id)):
    if auto_traders.get(user_id).emergency_stop:
        return {"executed": False, "reason": "Emergency stop is active."}
    if not settings.paper_trading:
        return {"executed": False, "reason": "Paper trading is disabled."}
    decision_data = await run_in_threadpool(make_decision, "BTC-GBP")
    return await execute_paper_decision(user_id, decision_data)


@app.post("/autotrader/start")
async def start_auto_trader(user_id: str = Depends(require_user_id)):
    if not settings.paper_trading:
        raise HTTPException(409, "Paper trading is disabled.")
    trader = auto_traders.get(user_id)
    if trader.emergency_stop:
        raise HTTPException(409, "Emergency stop is active.")
    # Verify the user ledger and storage before enabling automation.
    async with user_lock(user_id):
        await run_in_threadpool(get_portfolio_summary, user_id)
    async def execute_for_user(decision_data: dict) -> dict:
        return await execute_paper_decision(user_id, decision_data, automated=True)
    return await trader.start(execute_for_user)


@app.post("/autotrader/stop")
async def stop_auto_trader(user_id: str = Depends(require_user_id)):
    return await auto_traders.get(user_id).stop()


@app.post("/autotrader/emergency-stop")
async def emergency_stop_auto_trader(user_id: str = Depends(require_user_id)):
    return auto_traders.get(user_id).trigger_emergency_stop()


@app.post("/autotrader/reset-emergency-stop")
async def reset_emergency_stop(user_id: str = Depends(require_user_id)):
    return auto_traders.get(user_id).reset_emergency_stop()


@app.get("/autotrader/status")
async def auto_trader_status(user_id: str = Depends(require_user_id)):
    return auto_traders.get(user_id).status()
