import unittest

from auto_trader import AutoTrader


class AutoTraderSafetyTests(unittest.TestCase):
    def test_emergency_stop_blocks_restart(self):
        trader = AutoTrader()

        result = trader.trigger_emergency_stop()

        self.assertFalse(result["enabled"])
        self.assertTrue(result["emergency_stop"])
        self.assertTrue(trader.emergency_stop)

    def test_safety_lock_can_be_reset(self):
        trader = AutoTrader()

        trader.trigger_emergency_stop()
        result = trader.reset_emergency_stop()

        self.assertFalse(result["emergency_stop"])
        self.assertFalse(trader.emergency_stop)


if __name__ == "__main__":
    unittest.main()


class AutoTraderAsyncSafetyTests(unittest.IsolatedAsyncioTestCase):
    async def test_start_stop_is_idempotent_and_waits_for_inflight_execution(self):
        import asyncio
        from unittest.mock import patch
        trader = AutoTrader()
        entered, release = asyncio.Event(), asyncio.Event()
        calls = []
        async def execute(decision):
            calls.append(decision)
            entered.set()
            await release.wait()
            return {"executed": True}
        with patch("auto_trader.make_decision", return_value={"action": "BUY"}):
            await trader.start(execute)
            task = trader.task
            await trader.start(execute)
            self.assertIs(trader.task, task)
            await asyncio.wait_for(entered.wait(), 1)
            stop = asyncio.create_task(trader.stop())
            await asyncio.sleep(0)
            self.assertFalse(trader.enabled)
            self.assertFalse(stop.done())
            release.set()
            await asyncio.wait_for(stop, 1)
            self.assertEqual(len(calls), 1)
            self.assertEqual(trader.trades_today, 1)
            self.assertIsNone(trader.task)
            await trader.stop()

    async def test_emergency_during_analysis_prevents_execution(self):
        import asyncio
        import threading
        from unittest.mock import patch
        trader = AutoTrader()
        entered, release = threading.Event(), threading.Event()
        calls = []
        def decide(_):
            entered.set()
            release.wait(timeout=2)
            return {"action": "BUY"}
        async def execute(decision):
            calls.append(decision)
            return {"executed": True}
        with patch("auto_trader.make_decision", side_effect=decide):
            await trader.start(execute)
            await asyncio.wait_for(asyncio.to_thread(entered.wait), 1)
            trader.trigger_emergency_stop()
            release.set()
            await asyncio.wait_for(trader.stop(), 1)
        self.assertFalse(calls)
        self.assertTrue(trader.emergency_stop)

    async def test_registry_isolates_owners(self):
        from auto_trader import AutoTraderRegistry
        registry = AutoTraderRegistry()
        registry.get("alice").trigger_emergency_stop()
        self.assertFalse(registry.get("bob").emergency_stop)
        with self.assertRaises(ValueError):
            registry.get("")

    async def test_unconfirmed_write_stops_automation_without_claiming_no_fill(self):
        import asyncio
        from unittest.mock import patch
        from supabase_client import StorageError
        trader = AutoTrader()
        async def execute(_decision):
            raise StorageError("Write acknowledgement timed out.")
        with patch("auto_trader.make_decision", return_value={"action": "BUY"}):
            await trader.start(execute)
            await asyncio.wait_for(trader.task, 1)
        self.assertFalse(trader.enabled)
        self.assertIsNone(trader.last_result["executed"])
        self.assertIn("unconfirmed", trader.last_error)
