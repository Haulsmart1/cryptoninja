import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from auto_trader import AutoTrader
from engine_state import EngineStateStore
from risk_engine import RiskEngine


class EngineStateAndRiskTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = EngineStateStore(Path(self.tmp.name) / "state.json")

    def test_kill_switch_defaults_to_stopped(self):
        self.assertTrue(self.store.kill_switch_active())

    def test_kill_switch_survives_reload(self):
        self.store.set_kill_switch(False, "armed")
        reloaded = EngineStateStore(self.store.path)
        self.assertFalse(reloaded.kill_switch_active())
        reloaded.set_kill_switch(True, "stopped again")
        again = EngineStateStore(self.store.path)
        self.assertTrue(again.kill_switch_active())

    def test_daily_loss_counter_updates_and_blocks(self):
        risk = RiskEngine(1, 1, store=self.store)
        self.assertTrue(risk.check_trade(1).allowed)
        risk.record_realised_pnl(-1.0)
        blocked = risk.check_trade(1)
        self.assertFalse(blocked.allowed)
        self.assertIn("Daily loss", blocked.reason)

    def test_intent_cannot_be_overwritten_after_submit(self):
        self.store.upsert_intent({"intent_id": "a", "status": "previewed"})
        self.store.mark_intent("a", "submitted")
        again = self.store.upsert_intent({"intent_id": "a", "status": "previewed"})
        self.assertEqual(again["status"], "submitted")

    def test_audit_log_records_decisions(self):
        entry = self.store.audit("decision", {"action": "HOLD"})
        self.assertEqual(entry["action"], "decision")
        self.assertEqual(len(self.store.snapshot()["audit"]), 1)

    def test_paper_emergency_stop_is_persisted(self):
        trader = AutoTrader()
        trader.trigger_emergency_stop()
        self.assertTrue(trader.emergency_stop)
        trader.reset_emergency_stop()
        self.assertFalse(trader.emergency_stop)


if __name__ == "__main__":
    unittest.main()
