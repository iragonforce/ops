"""Exercise the live three-state lease with an isolated FIFO and fake GPU."""

from contextlib import contextmanager
from unittest.mock import Mock
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest


def load(name, filename):
    path = Path(__file__).resolve().parents[1] / "scripts" / filename
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


lease = load("test_scheduler_lease", "tensor-gpu-lease.py")
queue = load("test_scheduler_queue", "tensor-gpu-queue.py")
adapter = load("test_scheduler_backend", "tensor-gpu-systemd-adapter.py")


class GPU:
    idle = False
    reclaimed = 0
    manual_checks = 0
    manual_blocked = False
    owner = "live"
    cleanup_ok = True
    fail_prepare = False
    return_during_prepare = False

    @contextmanager
    def idle_guard(self, epoch=None):
        if not self.idle:
            raise lease.LeaseError("Tensor is in USER")
        yield 1

    def prepare_manual(self, resource):
        self.manual_checks += 1
        if self.manual_blocked:
            raise lease.LeaseError("Manual GPU unavailable")

    def prepare(self, resource, epoch):
        self.reclaimed += 1
        if self.fail_prepare:
            raise RuntimeError("interrupted reclamation")
        if self.return_during_prepare:
            self.idle = False

    def inspect_owner(self, identity):
        return self.owner

    def recover_workload(self, resource):
        return self.cleanup_ok


class ReclamationTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root / "lease" / "queue.sqlite3"
        self.jobs = root / "fifo" / "queue.sqlite3"
        self.gpu = GPU()
        self.manager = self.enterContext(lease.SchedulerLease(self.path, self.gpu))
        self.identity = lease.OwnerIdentity("12345678-abcd-1234-abcd-123456789abc", 100, 10)

    def acquire(self):
        return self.manager.acquire_job("worker", "qwen", self.identity)

    def test_manual_user_admission_never_reclaims_desktop(self):
        self.assertEqual(self.manager.scheduler_state(), "USER")
        with self.manager.job("manual-tts", "voxcpm2", self.identity, manual=True):
            self.assertEqual(self.manager.scheduler_state(), "ACTIVE")
            self.assertEqual(self.gpu.reclaimed, 0)
            self.assertEqual(self.gpu.manual_checks, 1)
        self.assertEqual(self.manager.scheduler_state(), "USER")
        self.assertEqual(self.manager.status()["leases"], 0)

    def test_manual_idle_admission_never_reclaims_desktop(self):
        self.gpu.idle = True
        with self.manager.job("manual-mineru", "mineru-standard", self.identity, manual=True):
            self.assertEqual(self.gpu.reclaimed, 0)
        self.assertEqual(self.manager.scheduler_state(), "IDLE")

    def test_manual_does_not_preempt_active_workload(self):
        self.gpu.idle = True
        token = self.acquire()
        with self.assertRaises(lease.LeaseError):
            self.manager.acquire_manual_job("manual", "voxcpm2", self.identity)
        self.assertEqual(self.manager.status()["leases"], 1)
        self.assertEqual(self.gpu.manual_checks, 0)
        self.manager.release_job(token)

    def test_manual_readiness_denial_is_non_destructive(self):
        self.gpu.manual_blocked = True
        with self.assertRaises(lease.LeaseError):
            self.manager.acquire_manual_job("manual", "voxcpm2", self.identity)
        self.assertEqual(self.manager.status()["leases"], 0)
        self.assertEqual(self.gpu.reclaimed, 0)

    def test_systemd_manual_probe_never_calls_reclaimer(self):
        probe = Mock()
        probe.service_state.return_value = "inactive"
        probe.gpu_memory.return_value = {"free_mib": 2048}
        runner = Mock()
        purge = Mock()
        backend = adapter.TensorSchedulerBackend(
            lease.LeaseError, run=runner, probe=probe, purge=purge, guard=Mock()
        )
        backend.prepare_manual("voxcpm2")
        purge.reclaim.assert_not_called()
        runner.assert_not_called()
        probe.gpu_memory.assert_called_once()

    def test_user_to_idle_reclaims_then_exclusive_active_and_user_after_finish(self):
        self.assertEqual(self.manager.scheduler_state(), "USER")
        with self.assertRaises(lease.LeaseError):
            self.acquire()
        self.assertEqual(self.gpu.reclaimed, 0)
        self.gpu.idle = True
        self.assertEqual(self.manager.scheduler_state(), "IDLE")
        token = self.acquire()
        self.assertEqual(self.gpu.reclaimed, 1)
        self.assertEqual(self.manager.scheduler_state(), "ACTIVE")
        with self.assertRaises(lease.LeaseError):
            self.acquire()
        self.gpu.idle = False
        self.assertEqual(self.manager.scheduler_state(), "ACTIVE")
        self.manager.release_job(token)
        self.assertEqual(self.manager.scheduler_state(), "USER")

    def test_interrupted_legacy_preparation_and_repeated_reclamation(self):
        self.gpu.idle = True
        self.manager._set_state("preparing", "embedding", True)
        for count in (1, 2):
            with lease.SchedulerLease(self.path, self.gpu) as restarted:
                self.assertEqual(restarted.scheduler_state(), "IDLE")
                token = restarted.acquire_job("worker", "qwen", self.identity)
                self.assertEqual(restarted.scheduler_state(), "ACTIVE")
                restarted.release_job(token)
                self.assertEqual(restarted.scheduler_state(), "IDLE")
                self.assertEqual(self.gpu.reclaimed, count)

    def test_user_return_during_prepare_denies_active_transition(self):
        self.gpu.idle = self.gpu.return_during_prepare = True
        with self.assertRaises(lease.LeaseError):
            self.acquire()
        self.assertEqual(self.manager.scheduler_state(), "USER")
        self.assertEqual(self.manager.status()["leases"], 0)

    def test_interrupted_reclaim_and_failed_startup_leave_pending_work(self):
        self.gpu.idle = True
        with queue.Queue(self.jobs) as jobs:
            first = jobs.submit_typed("embedding_batch", "v1", "a" * 64, "first")[0]
            second = jobs.submit_typed("qwen_chat", "v1", "b" * 64, "second")[0]
        self.gpu.fail_prepare = True
        with self.assertRaises(RuntimeError):
            self.acquire()
        self.gpu.fail_prepare = False
        with queue.Queue(self.jobs) as jobs:
            self.assertEqual(jobs.fifo_head()["id"], first)
            self.assertEqual(jobs.fifo_head()["attempts"], 0)
            token = self.acquire()
            current = jobs.claim("idle", "worker", kinds=("embedding_batch",), fifo=True)
            self.assertIsNone(jobs.claim("idle", "worker-2", kinds=("qwen_chat",), fifo=True))
            jobs.finish(first, "worker", attempt=current["attempt"], lease_token=current["lease_token"],
                        error="startup_failed", retryable=False)
            self.manager.release_job(token)
            self.assertEqual(self.manager.scheduler_state(), "IDLE")
            token = self.acquire()
            current = jobs.claim("idle", "worker", kinds=("qwen_chat",), fifo=True)
            self.assertEqual(current["id"], second)
            jobs.finish(second, "worker", attempt=current["attempt"], lease_token=current["lease_token"],
                        result_ref="result")
            self.manager.release_job(token)
            self.assertEqual(self.manager.scheduler_state(), "IDLE")

    def test_stale_owner_requires_cleanup_and_never_ignores_a_live_owner(self):
        self.gpu.idle = True
        self.acquire()
        with lease.SchedulerLease(self.path, self.gpu) as restarted:
            self.assertFalse(restarted.recover_interrupted())
            self.gpu.owner = "dead"
            self.gpu.cleanup_ok = False
            self.assertFalse(restarted.recover_interrupted())
            self.assertEqual(restarted.status()["leases"], 1)
            self.gpu.cleanup_ok = True
            self.assertTrue(restarted.recover_interrupted())
            self.assertEqual(restarted.scheduler_state(), "IDLE")

    def test_restarted_worker_recovers_persisted_receipt_without_retry(self):
        with queue.Queue(self.jobs) as jobs:
            job = jobs.submit_typed("embedding_batch", "v1", "a" * 64, "payload",
                                    interactive=True)[0]
            claim = jobs.claim("idle", "worker", kinds=("embedding_batch",), fifo=True)
            self.assertEqual(claim["id"], job)
        with queue.Queue(self.jobs) as jobs:
            jobs.recover_stale(worker_stopped=True, saved_result=lambda row: "saved-" + row["id"])
            row = jobs.db.execute("SELECT state,attempts,result_ref FROM jobs WHERE id=?", (job,)).fetchone()
            self.assertEqual(tuple(row), ("completed", 1, "saved-" + job))
            self.assertIsNone(jobs.fifo_head())

    def test_user_withdraws_only_unclaimed_interactive_receipts(self):
        with queue.Queue(self.jobs) as jobs:
            jobs.submit_typed("embedding_batch", "v1", "a" * 64, "interactive", interactive=True)
            durable = jobs.submit_typed("embedding_batch", "v1", "b" * 64, "durable")[0]
            jobs.refuse_interactive()
            self.assertEqual(jobs.summary()["counts"], {"cancelled": 1, "pending": 1})
            self.assertEqual(jobs.fifo_head()["id"], durable)


    def test_missing_ollama_with_no_cuda_owners_does_not_block_cleanup(self):
        probe = Mock()
        probe.compute_pids.return_value = []
        backend = adapter.TensorSchedulerBackend(lease.LeaseError, run=Mock(), probe=probe,
                                                 purge=Mock(), guard=Mock())
        backend._drain_ollama = Mock(side_effect=OSError("Ollama unavailable"))
        self.assertTrue(backend.recover_workload("ollama:embedding"))
        backend._drain_ollama.assert_not_called()

    def test_display_reclamation_reblanks_under_same_idle_epoch(self):
        probe = Mock()
        probe.service_state.return_value = "inactive"
        probe.gpu_memory.return_value = {"free_mib": 0}
        probe.compute_pids.return_value = []
        purge = Mock()
        purge.StandbyEnded = RuntimeError
        purge.standby_guard.side_effect = lambda _run_dir, epoch=None: self.gpu.idle_guard(epoch)
        purge.reclaim.side_effect = [0, 2]
        self.gpu.idle = True
        backend = adapter.TensorSchedulerBackend(lease.LeaseError, run=Mock(), probe=probe,
                                                 purge=purge, guard=Mock())
        model = self.path.parent / "fake-model.gguf"
        model.write_bytes(b"model")
        backend.LLAMA_MODEL = model
        desktop = Mock()
        backend._load = Mock(return_value=desktop)
        backend.prepare(backend.LLAMA_RESOURCE, 1)
        desktop.dispatch.assert_called_once_with('hl.dsp.dpms({action="off"})')
        self.assertEqual(purge.standby_guard.call_count, 2)
        purge.reclaim.assert_called_with(backend.RUN_DIR, 1, display_only=True)
