"""Persisted kill switch, daily loss, order intents, and audit log.

Default kill switch is STOPPED. Tests and local paper runs use a JSON file.
When Supabase is configured the same records can be written there, but this
module never places orders.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

ENGINE_DIR = Path(__file__).resolve().parent
DEFAULT_STATE_PATH = Path(
    os.getenv("ENGINE_STATE_PATH", str(ENGINE_DIR / "data" / "engine_state.json"))
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class EngineStateStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or DEFAULT_STATE_PATH
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._write(self._default())

    @staticmethod
    def _default() -> dict[str, Any]:
        return {
            "kill_switch": True,
            "kill_switch_reason": "Default stopped.",
            "paper_emergency_stop": False,
            "daily_loss_gbp": 0.0,
            "daily_loss_date": datetime.now(timezone.utc).date().isoformat(),
            "intents": {},
            "audit": [],
            "positions": {},
            "last_reconcile_at": None,
        }

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return self._default()
        return json.loads(self.path.read_text())

    def _write(self, payload: dict[str, Any]) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2))
        tmp.replace(self.path)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._read()

    def kill_switch_active(self) -> bool:
        return bool(self.snapshot().get("kill_switch", True))

    def paper_emergency_stop_active(self) -> bool:
        return bool(self.snapshot().get("paper_emergency_stop", False))

    def set_paper_emergency_stop(self, active: bool, reason: str) -> dict[str, Any]:
        with self._lock:
            state = self._read()
            state["paper_emergency_stop"] = bool(active)
            self._write(state)
        self.audit("paper_emergency_stop", {"active": active, "reason": reason})
        return self.snapshot()

    def set_kill_switch(self, active: bool, reason: str) -> dict[str, Any]:
        with self._lock:
            state = self._read()
            state["kill_switch"] = bool(active)
            state["kill_switch_reason"] = reason
            self._write(state)
        self.audit("kill_switch", {"active": active, "reason": reason})
        return self.snapshot()

    def daily_loss(self) -> float:
        state = self.snapshot()
        today = datetime.now(timezone.utc).date().isoformat()
        if state.get("daily_loss_date") != today:
            return 0.0
        return float(state.get("daily_loss_gbp") or 0.0)

    def add_daily_loss(self, loss_gbp: float) -> float:
        with self._lock:
            state = self._read()
            today = datetime.now(timezone.utc).date().isoformat()
            if state.get("daily_loss_date") != today:
                state["daily_loss_date"] = today
                state["daily_loss_gbp"] = 0.0
            if loss_gbp > 0:
                state["daily_loss_gbp"] = float(state.get("daily_loss_gbp") or 0.0) + float(loss_gbp)
            self._write(state)
            return float(state["daily_loss_gbp"])

    def get_intent(self, intent_id: str) -> dict[str, Any] | None:
        return self.snapshot().get("intents", {}).get(intent_id)

    def upsert_intent(self, intent: dict[str, Any]) -> dict[str, Any]:
        intent_id = str(intent["intent_id"])
        with self._lock:
            state = self._read()
            existing = state.setdefault("intents", {}).get(intent_id)
            if existing and existing.get("status") in {"submitted", "filled", "previewed"}:
                return existing
            state["intents"][intent_id] = intent
            self._write(state)
            return intent

    def mark_intent(self, intent_id: str, status: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            state = self._read()
            intent = state.setdefault("intents", {}).get(intent_id)
            if intent is None:
                raise KeyError(intent_id)
            intent["status"] = status
            intent["updated_at"] = _now()
            if extra:
                intent.update(extra)
            self._write(state)
            return intent

    def audit(self, action: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        entry = {
            "id": str(uuid4()),
            "action": action,
            "metadata": metadata or {},
            "created_at": _now(),
        }
        with self._lock:
            state = self._read()
            log = state.setdefault("audit", [])
            log.append(entry)
            state["audit"] = log[-2000:]
            self._write(state)
        return entry

    def set_positions(self, positions: dict[str, Any]) -> None:
        with self._lock:
            state = self._read()
            state["positions"] = positions
            state["last_reconcile_at"] = _now()
            self._write(state)


STATE = EngineStateStore()
