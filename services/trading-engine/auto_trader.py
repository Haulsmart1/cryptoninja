import asyncio
from datetime import datetime, timezone
from typing import Awaitable, Callable

from decision_engine import make_decision
from supabase_client import StorageError

DecisionCallback = Callable[[dict], Awaitable[dict]]


class AutoTrader:
    def __init__(self) -> None:
        self.enabled = False
        self.interval_seconds = 300
        self.min_confidence = 85
        self.max_risk_score = 50
        self.task: asyncio.Task | None = None
        self.last_decision: dict | None = None
        self.last_result: dict | None = None
        self.last_run_at: str | None = None
        self.last_error: str | None = None
        self.trades_today = 0
        self.emergency_stop = False
        self._trade_date = datetime.now(timezone.utc).date()
        self._wake = asyncio.Event()
        self._control_lock = asyncio.Lock()

    async def start(self, execute_callback: DecisionCallback) -> dict:
        async with self._control_lock:
            return await self._start(execute_callback)

    async def _start(self, execute_callback: DecisionCallback) -> dict:
        if self.emergency_stop:
            return {"enabled": False, "message": "Emergency stop is active."}
        if self.enabled:
            return {"enabled": True, "message": "Auto trader already running."}
        # A previous stopped cycle may still be settling a database write.
        if self.task and not self.task.done():
            await self.task
        if self.emergency_stop:
            return {"enabled": False, "message": "Emergency stop is active."}
        self.enabled = True
        self.last_error = None
        self._wake.clear()
        self.task = asyncio.create_task(self._loop(execute_callback))
        return {"enabled": True, "message": "Auto trader started."}

    async def stop(self) -> dict:
        # Set the stop flag immediately, even if a start request is settling.
        self.enabled = False
        self._wake.set()
        async with self._control_lock:
            return await self._stop()

    async def _stop(self) -> dict:
        self.enabled = False
        self._wake.set()
        task = self.task
        if task:
            # Never cancel a database write and then claim no trade was executed.
            await task
            if self.task is task:
                self.task = None
        return {"enabled": False, "message": "Auto trader stopped."}

    def trigger_emergency_stop(self) -> dict:
        self.enabled = False
        self.emergency_stop = True
        self._wake.set()
        return {"enabled": False, "emergency_stop": True, "message": "Emergency stop activated. Any already submitted paper trade will finish settling."}

    def reset_emergency_stop(self) -> dict:
        self.emergency_stop = False
        return {"emergency_stop": False, "message": "Emergency stop reset. Auto trader remains stopped."}

    async def _loop(self, execute_callback: DecisionCallback) -> None:
        try:
            while self.enabled and not self.emergency_stop:
                try:
                    decision = await asyncio.to_thread(make_decision, "BTC-GBP")
                    if not self.enabled or self.emergency_stop:
                        break
                    self.last_decision = decision
                    self.last_run_at = datetime.now(timezone.utc).isoformat()
                    self.last_error = None
                    self._reset_daily_count()
                    # The callback enforces the same confidence, risk and cash rules
                    # as manual execution, and journals HOLD/observed SELL decisions.
                    self.last_result = await execute_callback(decision)
                    if self.last_result.get("executed"):
                        self.trades_today += 1
                except asyncio.CancelledError:
                    raise
                except StorageError:
                    self.enabled = False
                    self.last_error = "Paper trade persistence is unconfirmed. Auto trader stopped; check trade history before restarting."
                    self.last_result = {"executed": None, "reason": self.last_error}
                except Exception:
                    self.last_error = "Auto-trader cycle failed. Check authentication, portfolio and market-data availability."
                    self.last_result = {"executed": False, "reason": self.last_error}
                if self.enabled and not self.emergency_stop:
                    try:
                        await asyncio.wait_for(self._wake.wait(), timeout=self.interval_seconds)
                    except asyncio.TimeoutError:
                        pass
        finally:
            self.enabled = False

    def _reset_daily_count(self) -> None:
        today = datetime.now(timezone.utc).date()
        if today != self._trade_date:
            self._trade_date, self.trades_today = today, 0

    def status(self) -> dict:
        self._reset_daily_count()
        return {
            "enabled": self.enabled, "emergency_stop": self.emergency_stop,
            "interval_seconds": self.interval_seconds, "min_confidence": self.min_confidence, "max_risk_score": self.max_risk_score,
            "last_run_at": self.last_run_at, "last_decision": self.last_decision, "last_result": self.last_result,
            "last_error": self.last_error, "trades_today": self.trades_today,
        }


class AutoTraderRegistry:
    def __init__(self) -> None:
        self._traders: dict[str, AutoTrader] = {}

    def get(self, user_id: str) -> AutoTrader:
        if not user_id:
            raise ValueError("user_id is required.")
        if user_id not in self._traders:
            self._traders[user_id] = AutoTrader()
        return self._traders[user_id]

    async def shutdown(self) -> None:
        for trader in self._traders.values():
            await trader.stop()


auto_traders = AutoTraderRegistry()
