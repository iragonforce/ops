"""Checks for deferred Photon switches without sending messages."""

import asyncio
import importlib.util
from pathlib import Path
import unittest


def module():
    path = Path(__file__).resolve().parents[1] / "compat" / "photon_follow.py"
    spec = importlib.util.spec_from_file_location("photon_follow", path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


class SwitchTests(unittest.IsolatedAsyncioTestCase):
    async def test_supersedes_pending_switch_when_photon_is_busy(self):
        first_attempt = asyncio.Event()
        may_switch = asyncio.Event()
        switched = []

        async def attempt(session_id, is_latest):
            first_attempt.set()
            if not may_switch.is_set():
                return False
            if is_latest():
                switched.append(session_id)
            return True

        pending = module().PendingSwitch(attempt, retry_interval=0)
        pending.offer("older")
        await asyncio.wait_for(first_attempt.wait(), 1)
        pending.offer("newer")
        may_switch.set()
        await asyncio.wait_for(pending.task, 1)
        self.assertEqual(switched, ["newer"])

    async def test_busy_retry_stops_after_terminal_result(self):
        attempted = []

        async def attempt(session_id, is_latest):
            attempted.append(session_id)
            return len(attempted) == 2

        pending = module().PendingSwitch(attempt, retry_interval=0)
        pending.offer("one")
        await asyncio.wait_for(pending.task, 1)
        self.assertEqual(attempted, ["one", "one"])
