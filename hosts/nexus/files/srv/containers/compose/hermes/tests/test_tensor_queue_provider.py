"""Verify the native Tensor model adapter against bounded worker responses."""

import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from tools.context import delegated_analyst_scope


SOURCE = Path(__file__).resolve().parents[1] / "model-providers/tensor-queue/__init__.py"
spec = importlib.util.spec_from_file_location("tested_tensor_queue_provider", SOURCE)
provider = importlib.util.module_from_spec(spec)
spec.loader.exec_module(provider)

JOB = "00000000-0000-4000-8000-000000000001"


class TensorProviderTest(unittest.TestCase):
    def request(self, content, **kwargs):
        return provider.Client(provider.ENDPOINT).create(
            model=provider.MODEL,
            messages=[
                {"role": "system", "content": "Private coordinator state must stay local."},
                {"role": "user", "content": content},
            ],
            **kwargs,
        ).choices[0].message.content

    @patch.object(provider, "_exchange")
    def test_only_analyst_text_leaves_process(self, exchange):
        exchange.side_effect = [
            {"job_id": JOB, "state": "completed"},
            {"job_id": JOB, "state": "completed", "result": "Fixture [line 4]."},
        ]
        with self.assertRaises(ValueError):
            self.request("Bounded task")
        with delegated_analyst_scope():
            with self.assertRaises(ValueError):
                self.request("Bounded task", tools=[{"type": "function"}])
            with self.assertRaises(ValueError):
                self.request([{"type": "text", "text": "Bounded task"}])
            exchange.assert_not_called()
            self.assertEqual(self.request("Bounded task"), "Fixture [line 4].")
        submit = exchange.call_args_list[0].args[0]
        self.assertEqual(submit["op"], "submit")
        self.assertEqual(submit["prompt"], "Bounded task")
        self.assertEqual(exchange.call_args_list[1].args[0], {"op": "result", "job_id": JOB})

    @patch.object(provider, "PENDING_SECONDS", 0)
    @patch.object(provider, "_exchange")
    def test_pending_returns_receipt_and_recovery_does_not_resubmit(self, exchange):
        exchange.side_effect = [
            {"job_id": JOB, "state": "pending"},
            {"job_id": JOB, "state": "completed", "result": "Recovered [line 4]."},
        ]
        with delegated_analyst_scope():
            pending = self.request("Bounded task")
            self.assertIn(f"Tensor job {JOB}: pending", pending)
            self.assertEqual(self.request(f"Recover Tensor job {JOB}"), "Recovered [line 4].")
        self.assertEqual([call.args[0]["op"] for call in exchange.call_args_list], ["submit", "result"])

    @patch.object(provider, "_exchange", side_effect=OSError("unavailable"))
    def test_transport_failure_replay_uses_the_same_id(self, exchange):
        with delegated_analyst_scope():
            self.assertIn("unavailable", self.request("Bounded task"))
            self.assertIn("unavailable", self.request("Bounded task"))
        self.assertEqual(exchange.call_args_list[0].args, exchange.call_args_list[1].args)

    @patch.object(provider, "_exchange")
    def test_refuses_mismatched_result_receipt(self, exchange):
        exchange.return_value = {
            "job_id": "00000000-0000-4000-8000-000000000002",
            "state": "completed",
            "result": "Wrong job",
        }
        with delegated_analyst_scope():
            self.assertIn("unavailable", self.request(f"Recover Tensor job {JOB}"))

    @patch.object(provider, "_exchange")
    def test_source_goal_dispatch_and_fresh_receipt_recovery(self, exchange):
        spec = {"snapshot": "fixture", "revision": "a" * 40}
        exchange.side_effect = [
            {"job_id": JOB, "state": "completed"},
            {"job_id": JOB, "state": "completed", "result": "Git-cited finding [S1]."},
            {"job_id": JOB, "state": "completed", "result": "Git-cited finding [S1]."},
        ]
        with delegated_analyst_scope():
            self.assertEqual(self.request(provider.SOURCE_PREFIX + json.dumps(spec)), "Git-cited finding [S1].")
            self.assertEqual(self.request(f"Recover Tensor job {JOB}"), "Git-cited finding [S1].")
        self.assertEqual(exchange.call_args_list[0].args[0], {"op": "source", "source": spec})
        self.assertEqual([call.args[0] for call in exchange.call_args_list[1:]], [{"op": "result", "job_id": JOB}] * 2)

    @patch.object(provider, "_exchange", side_effect=OSError("unavailable"))
    def test_source_unavailable_does_not_retry(self, exchange):
        with delegated_analyst_scope():
            self.assertIn("unavailable", self.request(provider.SOURCE_PREFIX + "{}"))
        exchange.assert_called_once()


if __name__ == "__main__":
    unittest.main()
