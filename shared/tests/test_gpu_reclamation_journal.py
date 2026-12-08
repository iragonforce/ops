"""Stage 3: private process-exit evidence, with no live GPU or desktop operations."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import signal
import stat
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
CONTROL = ROOT / 'hosts/tensor/files/.local/share/tensor-control'
SPEC = importlib.util.spec_from_file_location('stage3_checkpoint', CONTROL / 'gpu-app-checkpoint.py')
checkpoint = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checkpoint)
SPEC2 = importlib.util.spec_from_file_location('stage3_purge', CONTROL / 'vram_purge.py')
purge = importlib.util.module_from_spec(SPEC2)
SPEC2.loader.exec_module(purge)


class JournalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.run_dir = Path(temporary.name)
        (self.run_dir / checkpoint.LOCK).touch(mode=0o600)
        marker = self.run_dir / checkpoint.MARKER
        marker.write_text('standby\n')
        marker.chmod(0o600)
        self.marker = marker
        self.epoch = marker.stat().st_mtime_ns
        self.approved = {101: 111, 102: 222}
        self.capture()

    def capture(self):
        processes = {pid: {'pid': pid, 'ppid': 1, 'pgid': pid,
                            'comm': 'example', 'start_ticks': start,
                            'exe': '/usr/bin/example', 'cgroup': ''}
                     for pid, start in self.approved.items()}
        with patch.object(checkpoint, 'gpu_snapshot', return_value=[
                {'pid': pid, 'types': ['G']} for pid in self.approved]), \
             patch.object(checkpoint, 'hypr_snapshot', return_value=([], [])), \
             patch.object(checkpoint, 'process_snapshot', return_value=processes):
            checkpoint.capture(run_dir=self.run_dir, epoch=self.epoch)

    def journal(self):
        return checkpoint.ReclamationJournal(run_dir=self.run_dir, epoch=self.epoch,
                                            approved=self.approved)

    def test_private_atomic_journal_and_repeated_open(self):
        a = self.journal()
        self.assertEqual(a.state['entries'], {})
        self.assertEqual(stat.S_IMODE(a.path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(a.path.parent.stat().st_mode), 0o700)
        i = a.intent(101, 111, 'SIGTERM')
        a.delivery(101, i, True)
        b = self.journal()
        self.assertEqual(len(b.state['entries']['101']['attempts']), 1)
        self.assertFalse(list(b.path.parent.glob('.reclamation-*')))

    def test_intent_only_is_not_a_termination(self):
        a = self.journal()
        a.intent(101, 111, 'SIGTERM')  # Simulate crash before delivery report.
        self.assertFalse(a.observe_exit(101, self.run_dir / 'not-a-proc'))
        entry = self.journal().state['entries']['101']
        self.assertEqual(entry['attempts'][0]['status'], 'intent')
        self.assertIsNone(entry['exit_observed_at_ns'])

    def test_unsent_signal_is_not_a_termination(self):
        a = self.journal()
        i = a.intent(101, 111, 'SIGTERM')
        a.delivery(101, i, False)
        self.assertFalse(a.observe_exit(101, self.run_dir / 'not-a-proc'))
        self.assertIsNone(self.journal().state['entries']['101']['exit_observed_at_ns'])

    def test_delivered_then_missing_pid_is_confirmed_exit(self):
        a = self.journal()
        i = a.intent(101, 111, 'SIGTERM')
        a.delivery(101, i, True)
        self.assertTrue(a.observe_exit(101, self.run_dir / 'not-a-proc'))
        entry = self.journal().state['entries']['101']
        self.assertIsInstance(entry['exit_observed_at_ns'], int)
        self.assertEqual(entry['attempts'][0]['status'], 'sent')
        self.assertEqual(self.journal().state['purpose'], checkpoint.RECLAMATION_PURPOSE)

    def test_original_process_alive_is_not_marked_exited(self):
        root = self.run_dir / 'fakeproc'
        (root / '101').mkdir(parents=True)
        (root / '101/stat').write_text('101 (original app) S 1 1 ' + '0 ' * 16 + '111\n')
        a = self.journal()
        i = a.intent(101, 111, 'SIGTERM')
        a.delivery(101, i, True)
        self.assertFalse(a.observe_exit(101, root))
        self.assertIsNone(self.journal().state['entries']['101']['exit_observed_at_ns'])

    def test_zombie_or_pid_reuse_counts_as_original_exited(self):
        root = self.run_dir / 'fakeproc'
        (root / '101').mkdir(parents=True)
        statfile = root / '101/stat'
        a = self.journal()
        i = a.intent(101, 111, 'SIGTERM')
        a.delivery(101, i, True)
        statfile.write_text('101 (original app) Z 1 1 ' + '0 ' * 16 + '111\n')
        self.assertTrue(a.observe_exit(101, root))
        b = self.journal()
        i2 = b.intent(102, 222, 'SIGTERM')
        b.delivery(102, i2, True)
        (root / '102').mkdir()
        (root / '102/stat').write_text('102 (new app) S 1 1 ' + '0 ' * 16 + '999\n')
        self.assertTrue(b.observe_exit(102, root))

    def test_corrupt_or_symlink_journal_cannot_be_overwritten(self):
        a = self.journal()
        a.path.write_text('{garbage')
        with self.assertRaises(checkpoint.CheckpointError):
            self.journal()
        self.assertEqual(a.path.read_text(), '{garbage')
        a.path.unlink()
        target = self.run_dir / 'target'
        target.write_text('untouched')
        a.path.symlink_to(target)
        with self.assertRaises(checkpoint.CheckpointError):
            self.journal()
        self.assertEqual(target.read_text(), 'untouched')

    def test_unknown_pid_and_start_time_refused(self):
        a = self.journal()
        with self.assertRaises(checkpoint.CheckpointError):
            a.intent(999, 111, 'SIGTERM')
        with self.assertRaises(checkpoint.CheckpointError):
            a.intent(101, 999, 'SIGTERM')
        self.assertEqual(a._load()['entries'], {})

    def test_wake_prevents_journal_initialization(self):
        self.marker.write_text('recovering\n')
        with self.assertRaises(checkpoint.CheckpointError):
            self.journal()

    def test_missing_checkpoint_refuses_journal(self):
        self.journal()
        for path in (self.run_dir / checkpoint.CHECKPOINT_DIR).glob('*.json'):
            if not path.name.endswith('.reclamation.json'):
                path.unlink()
        with self.assertRaises(checkpoint.CheckpointError):
            self.journal()


class ReclaimerIntegrationTests(unittest.TestCase):
    """Use disposable fixtures; never invoke real signals or NVIDIA."""

    setUp = JournalTests.setUp
    capture = JournalTests.capture
    journal = JournalTests.journal

    def test_reclaimer_persists_intent_before_signal(self):
        events = []
        module = purge.load_checkpoint_module()
        # The inventory was created by the test fixture. Use the real journal.
        def fake_signal(fd, sig):
            evidence = self.journal().state['entries']['101']['attempts'][0]
            self.assertEqual(evidence['status'], 'intent')
            events.append(('signal', sig))
            return True

        with patch.object(purge, 'capture_reclamation_checkpoint', return_value={101: 111}), \
             patch.object(purge, 'targets', return_value=iter([(101, 10001)])), \
             patch.object(purge, 'signal_target', side_effect=fake_signal), \
             patch.object(purge, 'graphics_clients', return_value=set()), \
             patch.object(purge.time, 'sleep'), \
             patch.object(purge.os, 'close'):
            self.assertEqual(purge.reclaim(self.run_dir, self.epoch), 1)
        self.assertEqual(events, [('signal', signal.SIGTERM)])
        state = self.journal().state
        self.assertEqual(state['entries']['101']['attempts'][0]['status'], 'sent')
        self.assertIsNotNone(state['entries']['101']['exit_observed_at_ns'])

    def test_journal_failure_blocks_target_discovery_and_signals(self):
        with patch.object(purge, 'capture_reclamation_checkpoint', return_value={101: 111}), \
             patch.object(purge, 'open_termination_journal',
                          side_effect=purge.CheckpointUnavailable('disk failed')), \
             patch.object(purge, 'targets') as targets, \
             patch.object(purge, 'signal_target') as signal_target:
            with self.assertRaises(purge.CheckpointUnavailable):
                purge.reclaim(self.run_dir, self.epoch)
        targets.assert_not_called()
        signal_target.assert_not_called()

    def test_resume_after_term_prevents_kill(self):
        calls = []
        def fake_signal(fd, sig):
            calls.append(sig)
            self.marker.write_text('recovering\n')
            return True
        with patch.object(purge, 'capture_reclamation_checkpoint', return_value={101: 111}), \
             patch.object(purge, 'targets', return_value=iter([(101, 10001)])), \
             patch.object(purge, 'signal_target', side_effect=fake_signal), \
             patch.object(purge, 'graphics_clients', return_value={101}), \
             patch.object(purge.time, 'sleep'), \
             patch.object(purge.os, 'close'):
            with self.assertRaises(purge.StandbyEnded):
                purge.reclaim(self.run_dir, self.epoch)
        self.assertEqual(calls, [signal.SIGTERM])

    def test_unexited_pid_gets_term_then_kill(self):
        journal = self.journal()
        journal.observe_exit = lambda pid: False
        calls = []
        with patch.object(purge, 'capture_reclamation_checkpoint', return_value={101: 111}), \
             patch.object(purge, 'open_termination_journal', return_value=journal), \
             patch.object(purge, 'targets', return_value=iter([(101, 10001)])), \
             patch.object(purge, 'signal_target', side_effect=lambda fd, sig: calls.append(sig) or True), \
             patch.object(purge, 'graphics_clients', return_value={101}), \
             patch.object(purge.time, 'sleep'), \
             patch.object(purge.os, 'close'):
            self.assertEqual(purge.reclaim(self.run_dir, self.epoch), 1)
        self.assertEqual(calls, [signal.SIGTERM, signal.SIGKILL])
        attempts = self.journal().state['entries']['101']['attempts']
        self.assertEqual([a['signal'] for a in attempts], ['SIGTERM', 'SIGKILL'])
        self.assertTrue(all(a['status'] == 'sent' for a in attempts))


if __name__ == '__main__':
    unittest.main()
