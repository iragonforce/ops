"""Exercise standby reclamation against a disposable controller state."""

import fcntl
from collections import defaultdict
from contextlib import contextmanager
import importlib.util
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SOURCE = (Path(__file__).resolve().parents[2]
          / 'hosts/tensor/files/.local/share/tensor-control/vram_purge.py')
SPEC = importlib.util.spec_from_file_location('vram_purge', SOURCE)
purge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(purge)


class StandbyReclamationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run_dir = Path(self.temp.name)
        self.lock = self.run_dir / 'tensor-visual-standby.lock'
        self.lock.touch(mode=0o600)
        self.marker = self.run_dir / 'tensor-visual-standby.json'
        self.marker.touch(mode=0o600)
        self.marker.write_bytes(b'standby\n')
        self.epoch = self.marker.stat().st_mtime_ns
        # Older tests exercise pidfd and epoch mechanics independently of
        # checkpoint parsing; the dedicated checkpoint suite tests the real
        # pre-signal gate, saved inventory and PID/start-time matching.
        checkpoint = patch.object(purge, 'capture_reclamation_checkpoint',
                                  return_value=defaultdict(lambda: 111))
        checkpoint.start()
        self.addCleanup(checkpoint.stop)
        # These legacy pidfd/epoch tests use synthetic target descriptors and
        # intentionally bypass the separately tested evidence integration.
        journal = patch.object(purge, 'open_termination_journal')
        journal.start().return_value.observe_exit.return_value = False
        self.addCleanup(journal.stop)

    def test_user_rejected_before_gpu_discovery(self):
        self.marker.unlink()
        with patch.object(purge, 'targets') as targets:
            with self.assertRaises(purge.StandbyEnded):
                purge.reclaim(self.run_dir, self.epoch)
        targets.assert_not_called()

    def test_reclaim_journal_distinguishes_idle_pass_and_cancelled_pass(self):
        with (patch.object(purge.syslog, 'openlog'),
              patch.object(purge.syslog, 'syslog') as journal,
              patch.object(purge, '_reclaim', side_effect=[0, purge.StandbyEnded()])):
            self.assertEqual(purge.reclaim(self.run_dir, self.epoch), 0)
            with self.assertRaises(purge.StandbyEnded):
                purge.reclaim(self.run_dir, self.epoch)
        self.assertEqual([call.args[1] for call in journal.call_args_list],
                         ['event=vram-reclaim result=requested',
                          'event=vram-reclaim result=completed targets=0',
                          'event=vram-reclaim result=requested',
                          'event=vram-reclaim result=aborted reason=standby-ended'])

    def test_recovering_or_different_standby_epoch_denied(self):
        self.marker.write_bytes(b'recovering\n')
        with self.assertRaises(purge.StandbyEnded):
            with purge.standby_guard(self.run_dir, self.marker.stat().st_mtime_ns):
                self.fail('Recovery is not standby')
        self.marker.write_bytes(b'standby\n')
        with self.assertRaises(purge.StandbyEnded):
            with purge.standby_guard(self.run_dir, self.epoch - 1):
                self.fail('Another standby interval is not the same authorization')

    def test_active_transition_lock_denies_signal(self):
        with self.lock.open('rb') as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            with self.assertRaises(purge.StandbyEnded):
                with purge.standby_guard(self.run_dir, self.epoch):
                    self.fail('A concurrent standby transition must take priority')

    def test_standby_signals_app_and_stops_on_resume(self):
        delivered = []

        def signal_target(fd, sig):
            delivered.append((fd, sig))
            if len(delivered) == 1:
                self.marker.write_bytes(b'recovering\n')

        with patch.object(purge, 'targets', return_value=iter([(101, 41), (102, 42)])), \
                patch.object(purge.os, 'close'), \
                patch.object(purge, 'signal_target', side_effect=signal_target):
            # Keep real controller descriptors live for the duration of the test.
            purge.os.close.side_effect = self._close_real_except_targets
            with self.assertRaises(purge.StandbyEnded):
                purge.reclaim(self.run_dir, self.epoch)
        self.assertEqual(delivered, [(41, signal.SIGTERM)])

    def test_escalates_original_standby_target_once(self):
        with patch.object(purge, 'targets', return_value=iter([(101, 41)])), \
                patch.object(purge.os, 'close', side_effect=self._close_real_except_targets), \
                patch.object(purge, 'graphics_clients', return_value={101, 103}), \
                patch.object(purge, 'signal_target') as send, patch.object(purge.time, 'sleep'):
            self.assertEqual(purge.reclaim(self.run_dir, self.epoch), 1)
        self.assertEqual([args.args for args in send.call_args_list],
                         [(41, signal.SIGTERM), (41, signal.SIGKILL)])

    def test_standby_terminates_a_disposable_same_user_client(self):
        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
        try:
            descriptor = os.pidfd_open(child.pid)
            with patch.object(purge, 'targets', return_value=iter([(child.pid, descriptor)])), \
                    patch.object(purge, 'graphics_clients', return_value=set()), \
                    patch.object(purge.time, 'sleep', side_effect=lambda _: child.wait(timeout=5)):
                self.assertEqual(purge.reclaim(self.run_dir, self.epoch), 1)
            self.assertEqual(child.returncode, -signal.SIGTERM)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)

    def test_nvidia_compute_only_clients_are_not_desktop_candidates(self):
        output = '\n'.join(('# gpu pid type sm', '    0   123   G -',
                            '    0   234   C+G -', '    0   345   C -', '    1   -   - -'))
        with patch.object(purge.subprocess, 'run', return_value=subprocess.CompletedProcess(
                args=[], returncode=0, stdout=output)):
            self.assertEqual(purge.graphics_clients(), {123, 234})

    def test_manual_in_user_does_not_load_scheduler_or_reclaim(self):
        self.marker.unlink()
        with patch.object(purge, 'load_scheduler_module') as load, \
                patch.object(purge, 'reclaim') as reclaim:
            with self.assertRaises(purge.StandbyEnded):
                purge.operator_reclaim(self.run_dir)
        load.assert_not_called()
        reclaim.assert_not_called()

    def test_manual_requires_no_active_lease_under_both_existing_locks(self):
        events = []
        holders = ['live job']
        lease_dir = self.run_dir / 'tensor-gpu-lease'
        lease_dir.mkdir()
        (lease_dir / 'queue.sqlite3').touch()

        @contextmanager
        def fake_worker_lock(path):
            events.append('worker')
            try:
                yield
            finally:
                events.append('worker released')

        class Manager:
            def __init__(self, path, backend):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            @contextmanager
            def _guard(self):
                events.append('lease')
                try:
                    yield
                finally:
                    events.append('lease released')

            def _holders(self):
                return holders

        class QueueModule:
            class QueueError(Exception):
                pass

            worker_lock = staticmethod(fake_worker_lock)

        class LeaseModule:
            class LeaseError(Exception):
                pass

            LeaseManager = Manager

        def reclaim(run_dir, epoch):
            self.assertEqual(run_dir, self.run_dir)
            self.assertEqual(epoch, self.epoch)
            events.append('reclaim')
            return 1

        with patch.object(purge, 'load_scheduler_module', side_effect=lambda name: {
                    'tensor-gpu-queue': QueueModule, 'tensor-gpu-lease': LeaseModule,
                }[name]), patch.object(purge, 'reclaim', side_effect=reclaim):
            with self.assertRaises(purge.GPUUnavailable):
                purge.operator_reclaim(self.run_dir, state_dir=self.run_dir)
            self.assertEqual(events, ['worker', 'lease', 'lease released', 'worker released'])
            events.clear()
            holders.clear()
            self.assertEqual(purge.operator_reclaim(self.run_dir, state_dir=self.run_dir), 1)
            self.assertEqual(events, ['worker', 'lease', 'reclaim', 'lease released', 'worker released'])

    @staticmethod
    def _close_real_except_targets(fd):
        if fd not in {41, 42}:
            original_close(fd)


original_close = os.close


if __name__ == '__main__':
    unittest.main()
