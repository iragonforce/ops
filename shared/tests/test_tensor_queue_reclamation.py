"""Exercise the live three-state lease with an isolated FIFO and fake GPU."""

from contextlib import contextmanager
from unittest.mock import Mock
import importlib.util
import os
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
    owner = "live"
    cleanup_ok = True
    fail_prepare = False
    return_during_prepare = False

    @contextmanager
    def idle_guard(self, epoch=None):
        if not self.idle:
            raise lease.LeaseError("Tensor is in USER")
        yield 1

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

    def test_unowned_compute_refused_before_wallpaper_stop(self):
        probe = Mock()
        probe.service_state.side_effect = lambda name, run: (
            'active' if name == adapter.WALLPAPER_UNIT else 'inactive')
        probe.compute_pids.return_value = [1234]
        purge = Mock()
        purge.StandbyEnded = RuntimeError
        purge.standby_guard.side_effect = (
            lambda _run_dir, epoch=None: self.gpu.idle_guard(epoch))
        self.gpu.idle = True
        controller = Mock()
        backend = adapter.TensorSchedulerBackend(
            lease.LeaseError, run=controller, probe=probe,
            purge=purge, guard=Mock())
        with self.assertRaisesRegex(lease.LeaseError, 'unowned compute'):
            backend.prepare(backend.LLAMA_RESOURCE, 1)
        controller.assert_not_called()
        purge.reclaim.assert_not_called()

    def test_gpu_reclamation_keeps_hyprland_wake_path(self):
        probe = Mock()
        probe.service_state.return_value = "inactive"
        probe.compute_pids.return_value = []
        purge = Mock()
        purge.StandbyEnded = RuntimeError
        purge.standby_guard.side_effect = lambda _run_dir, epoch=None: self.gpu.idle_guard(epoch)
        purge.reclaim.return_value = 2
        self.gpu.idle = True
        backend = adapter.TensorSchedulerBackend(lease.LeaseError, run=Mock(),
                                                 probe=probe, purge=purge, guard=Mock())
        backend.prepare(backend.LLAMA_RESOURCE, 1)
        purge.reclaim.assert_called_once_with(backend.RUN_DIR, 1)
        self.assertEqual(purge.standby_guard.call_count, 2)

    def test_desktop_compute_exemption_requires_exact_executable_and_unit(self):
        proc = self.path.parent / 'fake-proc'
        uid = os.geteuid()
        prefix = f'0::/user.slice/user-{uid}.slice/user@{uid}.service/app.slice/'
        for pid, exe, cgroup, expected in (
            (1, '/usr/bin/swaync', prefix + 'swaync.service', 'swaync.service'),
            (2, '/opt/linux-wallpaperengine/linux-wallpaperengine',
             prefix + adapter.WALLPAPER_UNIT, adapter.WALLPAPER_UNIT),
            (3, '/tmp/swaync', prefix + 'swaync.service', None),
            (4, '/usr/bin/swaync', prefix + 'unrelated.service', None),
            (5, '/usr/bin/swaync', prefix + 'unrelated.service/swaync.service', None),
        ):
            process = proc / str(pid)
            process.mkdir(parents=True)
            (process / 'exe').symlink_to(exe)
            (process / 'cgroup').write_text(cgroup + '\n')
            self.assertEqual(adapter.TensorSchedulerBackend._desktop_compute_unit(pid, proc_root=proc), expected)
        self.assertIsNone(adapter.TensorSchedulerBackend._desktop_compute_unit(6, proc_root=proc))

    def test_swayosd_exemption_requires_the_active_local_wayland_seat(self):
        uid = os.geteuid()
        proc = self.path.parent / 'fake-proc'
        process = proc / '41'
        process.mkdir(parents=True)
        (process / 'exe').symlink_to('/usr/bin/swayosd-server')
        cgroup = process / 'cgroup'
        valid_group = f'0::/user.slice/user-{uid}.slice/session-c2.scope\n'
        cgroup.write_text(valid_group)
        valid_session = (f'User={uid}\nSeat=seat0\nRemote=no\nScope=session-c2.scope\n'
                         'Type=wayland\nState=active\nClass=user\n')
        loginctl = Mock(return_value=valid_session)
        classify = adapter.TensorSchedulerBackend._desktop_compute_unit
        self.assertEqual(classify(41, proc_root=proc, run=loginctl), adapter.SWAYOSD_DESKTOP)
        self.assertEqual(loginctl.call_args.args[0][-1], 'c2')
        for before, wrong in (('Remote=no', 'Remote=yes'), ('Type=wayland', 'Type=tty'),
                              ('Seat=seat0', 'Seat=seat1'), ('State=active', 'State=closing'),
                              ('Scope=session-c2.scope', 'Scope=session-other.scope')):
            loginctl.return_value = valid_session.replace(before, wrong)
            self.assertIsNone(classify(41, proc_root=proc, run=loginctl))
        loginctl.return_value = valid_session
        cgroup.write_text(valid_group.strip() + '/unrelated.scope\n')
        self.assertIsNone(classify(41, proc_root=proc, run=loginctl))
        cgroup.write_text(valid_group)
        (process / 'exe').unlink()
        (process / 'exe').symlink_to('/tmp/swayosd-server')
        self.assertIsNone(classify(41, proc_root=proc, run=loginctl))

    def test_managed_wallpaper_must_drain_before_reclaim_swaync_stays(self):
        self.gpu.idle = True
        for wallpaper_drains in (True, False):
            with self.subTest(wallpaper_drains=wallpaper_drains):
                probe, purge, controller = Mock(), Mock(), Mock()
                wallpaper = iter(('active', 'deactivating', 'inactive'))
                probe.service_state.side_effect = lambda unit, _: (
                    next(wallpaper) if unit == adapter.WALLPAPER_UNIT else 'inactive')
                probe.compute_pids.side_effect = [[41, 42, 43], [42, 43] if wallpaper_drains else [41, 42, 43], [42, 43]]
                purge.StandbyEnded = RuntimeError
                purge.standby_guard.side_effect = lambda _, epoch=None: self.gpu.idle_guard(epoch)
                purge.reclaim.return_value = 0
                backend = adapter.TensorSchedulerBackend(lease.LeaseError, run=controller,
                                                         probe=probe, purge=purge, guard=Mock())
                units = {41: adapter.WALLPAPER_UNIT, 42: adapter.SWAYNC_UNIT, 43: adapter.SWAYOSD_DESKTOP}
                backend._desktop_compute_unit = Mock(side_effect=lambda pid, **_: units.get(pid))
                if wallpaper_drains:
                    backend.prepare(backend.LLAMA_RESOURCE, 1)
                    purge.reclaim.assert_called_once()
                else:
                    with self.assertRaisesRegex(lease.LeaseError, 'after wallpaper stop'):
                        backend.prepare(backend.LLAMA_RESOURCE, 1)
                    purge.reclaim.assert_not_called()
                controller.assert_called_once_with(['/usr/bin/systemctl', '--user', '--no-block', 'stop', adapter.WALLPAPER_UNIT])
