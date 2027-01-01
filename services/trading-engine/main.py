from math import isfinite

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from analysis import analyze_market
from auth import require_user_id
from auto_trader import auto_traders
from config import settings
from decision_engine import make_decision
from engine_state import STATE
from isolation import IsolationError, assert_engine_qa_configuration
from ledger import restore_broker
from market_data import get_btc_price
from paper_broker import PaperBroker
from portfolio import _load_user_trades, get_portfolio_summary
from risk_engine import RiskEngine
from supabase_client import SupabaseLogger

print("LOADING ROOT TRADING ENGINE main.py")

app = FastAPI(title=settings.app_name)

risk_engine = RiskEngine(
    max_trade_size_gbp=settings.max_trade_size_gbp,
    max_daily_loss_gbp=settings.max_daily_loss_gbp,
)

logger = SupabaseLogger(
    settings.supabase_url,
    settings.supabase_service_key,
)


class PaperOrderRequest(BaseModel):
    symbol: str = Field(default="BTC-GBP", min_length=3)
    side: str = Field(default="buy")
    amount_gbp: float
    user_id: str | None = None
    userId: str | None = None


def qa_ready() -> None:
    try:
        assert_engine_qa_configuration(
            settings.supabase_url,
            settings.supabase_service_key,
        )
    except IsolationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


def load_user_broker(user_id: str) -> PaperBroker:
    return restore_broker(
        _load_user_trades(user_id),
        settings.starting_balance_gbp,
        settings.max_trade_size_gbp,
    )


async def persist_fill(user_id: str, broker: PaperBroker, trade) -> dict:
    try:
        saved = await logger.log_paper_trade(
            user_id,
            trade.__dict__,
            broker.cash_gbp,
        )
    except Exception as error:
        raise HTTPException(
            status_code=503,
            detail="Paper fill was not saved. The ledger is unchanged.",
        ) from error

    portfolio_after = get_portfolio_summary(user_id)
    try:
        await logger.log_portfolio_snapshot(user_id, portfolio_after)
    except Exception:
        # Cash and history come from paper_trade_logs. A snapshot miss is
        # reported by later reads rather than inventing an unsaved fill.
        pass

    return {
        "executed": True,
        "trade": trade.__dict__,
        "cash_gbp": portfolio_after["cash"],
        "saved": saved,
        "portfolio": portfolio_after,
    }


@app.get("/")
def root():
    qa_ready()
    return {
        "name": settings.app_name,
        "environment": settings.environment,
        "paper_trading": settings.paper_trading,
        "status": "online",
    }


@app.get("/health")
def health():
    try:
        qa_ready()
    except HTTPException:
        return JSONResponse(
            {
                "status": "unready",
                "paper_trading": True,
            },
            status_code=503,
        )
    return {
        "status": "healthy",
        "paper_trading": settings.paper_trading,
    }


@app.get("/market/btc")
def market_btc():
    qa_ready()
    return {
        "symbol": "BTC-GBP",
        "price": get_btc_price(),
    }


@app.get("/analysis/{symbol}")
def analysis(symbol: str):
    qa_ready()
    return analyze_market(symbol.upper())


@app.get("/decision/{symbol}")
def decision(symbol: str):
    qa_ready()
    return make_decision(symbol.upper())


@app.get("/portfolio")
def portfolio(
    user_id: str = Depends(require_user_id),
):
    qa_ready()
    return get_portfolio_summary(user_id)


@app.get("/paper/history")
def paper_history(
    user_id: str = Depends(require_user_id),
):
    qa_ready()
    trades = _load_user_trades(user_id)
    return {
        "trades": trades,
        "cash_gbp": get_portfolio_summary(user_id)["cash"],
    }


async def execute_paper_decision(
    user_id: str,
    decision_data: dict,
) -> dict:
    trader = auto_traders.get(user_id)

    if trader.emergency_stop:
        return {
            "executed": False,
            "reason": "Emergency stop is active.",
        }

    if not settings.paper_trading:
        return {
            "executed": False,
            "reason": "Paper trading is disabled.",
        }

    action = str(
        decision_data.get("action", "HOLD")
    ).upper()

    portfolio_before = get_portfolio_summary(user_id)
    STATE.audit(
        "decision",
        {"user_id": user_id, "decision": decision_data, "portfolio": portfolio_before},
    )

    open_positions = portfolio_before.get("open_positions") or []
    owned_qty = 0.0
    avg_entry = 0.0
    for position in open_positions:
        if str(position.get("symbol", "")).upper() == str(
            decision_data.get("symbol", "BTC-GBP")
        ).upper():
            owned_qty = float(position.get("quantity") or 0)
            avg_entry = float(position.get("average_entry") or 0)

    live_price = float(decision_data.get("price") or 0)
    stop_loss = decision_data.get("stop_loss")
    if owned_qty > 0 and stop_loss and live_price > 0 and live_price <= float(stop_loss):
        action = "SELL"
        decision_data = {**decision_data, "action": "SELL", "reason": "Stop-loss hit."}

    if action == "BUY" and owned_qty > 0:
        return {
            "executed": False,
            "reason": "Position already open; refusing a repeated buy.",
            "decision": decision_data,
        }

    if action == "SELL":
        if owned_qty <= 0:
            return {
                "executed": False,
                "reason": "No owned position to sell.",
                "decision": decision_data,
            }
        price = live_price if live_price > 0 else float(get_btc_price())
        broker = load_user_broker(user_id)
        try:
            trade = broker.execute_trade(
                symbol=str(decision_data.get("symbol", "BTC-GBP")),
                side="sell",
                quantity=owned_qty,
                price=price,
                reason=str(decision_data.get("reason") or "Strategy exit."),
            )
        except ValueError as error:
            return {
                "executed": False,
                "reason": str(error),
                "decision": decision_data,
            }
        pnl = (price - avg_entry) * owned_qty if avg_entry else 0.0
        risk_engine.record_realised_pnl(pnl)
        result = await persist_fill(user_id, broker, trade)
        STATE.audit("paper_sell", {"user_id": user_id, "trade": trade.__dict__, "pnl": pnl})
        result["decision"] = decision_data
        return result

    if action != "BUY":
        reasons = decision_data.get("reasons", [])
        reason = decision_data.get("reason")

        if not reason and isinstance(reasons, list):
            reason = "; ".join(
                str(item)
                for item in reasons
                if item
            )

        signal = {
            "symbol": decision_data.get(
                "symbol",
                "BTC-GBP",
            ),
            "side": action.lower(),
            "confidence": int(
                decision_data.get("confidence", 0)
            ),
            "reason": reason or (
                f"{action} decision recorded."
            ),
        }

        await logger.log_ai_signal(
            user_id,
            signal,
            executed=False,
        )

        await logger.log_ai_memory(
            user_id,
            decision_data,
            portfolio_before,
            executed=False,
        )

        return {
            "executed": False,
            "reason": f"{action} execution is not enabled yet.",
            "decision": decision_data,
        }

    price = float(decision_data.get("price", 0))
    position_size_gbp = float(
        decision_data.get("position_size_gbp", 0)
    )

    if price <= 0 or position_size_gbp <= 0:
        await logger.log_ai_memory(
            user_id,
            decision_data,
            portfolio_before,
            executed=False,
        )

        return {
            "executed": False,
            "reason": "Invalid price or position size.",
        }

    available_cash = float(
        portfolio_before.get("cash", 0)
    )

    trade_value = min(
        position_size_gbp,
        available_cash,
        float(settings.max_trade_size_gbp),
    )

    if trade_value <= 0:
        await logger.log_ai_memory(
            user_id,
            decision_data,
            portfolio_before,
            executed=False,
        )

        return {
            "executed": False,
            "reason": "Insufficient paper cash.",
        }

    quantity = round(trade_value / price, 8)
    risk_decision = risk_engine.check_trade(trade_value)

    signal = {
        "symbol": decision_data["symbol"],
        "side": "buy",
        "quantity": quantity,
        "price": price,
        "confidence": decision_data["confidence"],
        "reason": "; ".join(
            decision_data.get("reasons", [])
        ),
    }

    if not risk_decision.allowed:
        await logger.log_ai_signal(
            user_id,
            signal,
            executed=False,
        )

        await logger.log_ai_memory(
            user_id,
            decision_data,
            portfolio_before,
            executed=False,
        )

        return {
            "executed": False,
            "reason": risk_decision.reason,
        }

    broker = load_user_broker(user_id)

    try:
        trade = broker.execute_trade(
            symbol=signal["symbol"],
            side=signal["side"],
            quantity=signal["quantity"],
            price=signal["price"],
            reason=signal["reason"],
        )
    except ValueError as error:
        return {
            "executed": False,
            "reason": str(error),
            "decision": decision_data,
        }

    result = await persist_fill(user_id, broker, trade)

    await logger.log_ai_signal(
        user_id,
        signal,
        executed=True,
    )

    await logger.log_ai_memory(
        user_id,
        decision_data,
        portfolio_before,
        executed=True,
    )

    result["decision"] = decision_data
    return result


@app.post("/paper/order")
async def place_paper_order(
    payload: PaperOrderRequest,
    user_id: str = Depends(require_user_id),
):
    qa_ready()

    if payload.user_id or payload.userId:
        raise HTTPException(
            status_code=400,
            detail="Client-supplied user ids are not accepted.",
        )

    symbol = payload.symbol.strip().upper()
    side = payload.side.strip().lower()
    amount = float(payload.amount_gbp)

    if symbol != "BTC-GBP":
        raise HTTPException(
            status_code=400,
            detail="Only BTC-GBP paper orders are supported.",
        )
    if side not in {"buy", "sell"}:
        raise HTTPException(
            status_code=400,
            detail="Paper order side must be buy or sell.",
        )
    if not isfinite(amount) or amount <= 0:
        raise HTTPException(
            status_code=400,
            detail="Paper order amount must be a positive number of pounds.",
        )
    if amount > float(settings.max_trade_size_gbp):
        raise HTTPException(
            status_code=400,
            detail="Paper order exceeds the £1 simulated order cap.",
        )

    price = float(get_btc_price())
    if not isfinite(price) or price <= 0:
        raise HTTPException(
            status_code=503,
            detail="Paper market price is unavailable.",
        )

    quantity = round(amount / price, 8)
    if quantity * price > float(settings.max_trade_size_gbp):
        quantity = round(
            float(settings.max_trade_size_gbp) / price,
            8,
        )
    broker = load_user_broker(user_id)

    try:
        trade = broker.execute_trade(
            symbol=symbol,
            side=side,
            quantity=quantity,
            price=price,
            reason=f"User simulated {side} of £{amount:.2f}.",
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    if trade.value_gbp > float(settings.max_trade_size_gbp) + 1e-9:
        raise HTTPException(
            status_code=400,
            detail="Paper order exceeds the £1 simulated order cap.",
        )

    return await persist_fill(user_id, broker, trade)


@app.post("/paper/run-once")
async def run_paper_once(
    user_id: str = Depends(require_user_id),
):
    qa_ready()
    portfolio_before = get_portfolio_summary(user_id)

    await logger.log_portfolio_snapshot(
        user_id,
        portfolio_before,
    )

    positions = portfolio_before.get("open_positions") or []
    owned_qty = 0.0
    for position in positions:
        if str(position.get("symbol", "")).upper() == "BTC-GBP":
            owned_qty = float(position.get("quantity") or 0)
    decision_data = make_decision(
        "BTC-GBP",
        account_balance_gbp=float(portfolio_before.get("cash") or 0)
        + float(portfolio_before.get("market_value") or 0),
        position_qty=owned_qty,
    )

    return await execute_paper_decision(
        user_id,
        decision_data,
    )


@app.post("/autotrader/start")
async def start_auto_trader(
    user_id: str = Depends(require_user_id),
):
    qa_ready()
    trader = auto_traders.get(user_id)

    async def execute_for_user(decision_data: dict) -> dict:
        return await execute_paper_decision(
            user_id,
            decision_data,
        )

    def decide_for_user() -> dict:
        portfolio_now = get_portfolio_summary(user_id)
        owned_qty = 0.0
        for position in portfolio_now.get("open_positions") or []:
            if str(position.get("symbol", "")).upper() == "BTC-GBP":
                owned_qty = float(position.get("quantity") or 0)
        equity = float(portfolio_now.get("cash") or 0) + float(
            portfolio_now.get("market_value") or 0
        )
        return make_decision(
            "BTC-GBP",
            account_balance_gbp=equity,
            position_qty=owned_qty,
        )

    return await trader.start(execute_for_user, decide_for_user)


@app.post("/autotrader/stop")
async def stop_auto_trader(
    user_id: str = Depends(require_user_id),
):
    qa_ready()
    return await auto_traders.get(user_id).stop()


@app.post("/autotrader/emergency-stop")
def emergency_stop_auto_trader(
    user_id: str = Depends(require_user_id),
):
    qa_ready()
    return auto_traders.get(
        user_id
    ).trigger_emergency_stop()


@app.post("/autotrader/reset-emergency-stop")
def reset_emergency_stop(
    user_id: str = Depends(require_user_id),
):
    qa_ready()
    return auto_traders.get(
        user_id
    ).reset_emergency_stop()


@app.get("/autotrader/status")
def auto_trader_status(
    user_id: str = Depends(require_user_id),
):
    qa_ready()
    return auto_traders.get(user_id).status()
