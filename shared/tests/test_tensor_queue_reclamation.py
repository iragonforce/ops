"""Test standby reclamation through the existing FIFO and lease checks."""

from contextlib import nullcontext
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch


SOURCE = Path(__file__).resolve().parents[1] / "scripts/tensor_gpu_embedding.py"
spec = importlib.util.spec_from_file_location("tested_tensor_gpu_worker", SOURCE)
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


class ReclamationTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.queue_path = Path(directory) / "queue.sqlite3"
        self.queue = self.enterContext(worker.Queue(self.queue_path))
        self.embedding = self.queue.submit_typed("embedding_batch", "v1", "a" * 64, "first")[0]
        self.chat = self.queue.submit_typed("qwen_chat", "v1", "b" * 64, "last")[0]
        self.manager = Mock()
        self.manager._guard.side_effect = nullcontext
        self.manager._state.return_value = {"mode": "normal"}
        self.manager._holders.return_value = []
        self.backend = Mock()
        self.backend.preflight.return_value = False
        self.backend.snapshot.return_value = {"reasons": ["cuda_compute_processes_present"]}
        self.epoch = self.enterContext(patch.object(worker, "_standby_epoch", return_value="123"))
        self.purge = self.enterContext(patch.object(worker, "_run_reclaim", return_value=0))

    def check(self, queue=None):
        queue = queue or self.queue
        return worker._prepare_fifo_head(queue, queue.fifo_head(), self.manager, self.backend)

    def test_awake_and_leases_prevent_cleanup(self):
        self.epoch.return_value = None
        self.assertFalse(self.check())
        self.epoch.return_value = "123"
        self.manager._holders.return_value = [object()]
        self.assertFalse(self.check())
        self.purge.assert_not_called()
        self.backend.preflight.assert_not_called()

    def test_preflight_and_admission_preserve_fifo(self):
        self.backend.preflight.side_effect = [False, True]
        self.assertTrue(self.check())
        self.purge.assert_called_once_with("123")
        self.assertEqual(self.queue.fifo_head()["id"], self.embedding)
        self.assertIsNone(self.queue.claim("idle", "test", fifo=True, kinds=("qwen_chat",)))

    def test_user_transition_withdraws_admission(self):
        self.backend.preflight.side_effect = [False, True]
        self.epoch.side_effect = ["123", "123", None]
        self.assertFalse(self.check())
        self.purge.assert_called_once_with("123")

    def test_failed_cleanup_is_fenced_across_worker_restarts(self):
        self.purge.side_effect = subprocess.TimeoutExpired("vram-purge", 15)
        self.assertFalse(self.check())
        with worker.Queue(self.queue_path) as reopened:
            self.assertIsNone(self.check(reopened))
        self.purge.assert_called_once_with("123")
        self.assertEqual(self.queue.fifo_head()["attempts"], 0)
        self.epoch.return_value = "124"
        self.purge.side_effect = None
        self.backend.preflight.side_effect = [False, True]
        self.assertTrue(self.check())
        self.assertEqual(self.purge.call_count, 2)

    def test_paused_and_superseded_heads_do_not_purge(self):
        stale = self.queue.fifo_head()
        self.queue.set_paused(True)
        self.assertFalse(self.check())
        self.queue.set_paused(False)
        self.queue.transition(self.embedding, "cancel")
        self.assertFalse(worker._prepare_fifo_head(self.queue, stale, self.manager, self.backend))
        self.purge.assert_not_called()


if __name__ == "__main__":
    unittest.main()
