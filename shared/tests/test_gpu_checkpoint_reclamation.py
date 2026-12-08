"""Stage 2: isolated checkpoint-to-reclaimer admission tests. Never touch a live GPU."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'hosts/tensor/files/.local/share/tensor-control/vram_purge.py'
SPEC = importlib.util.spec_from_file_location('gpu_checkpoint_reclamation_test', SOURCE)
purge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(purge)


class CheckpointReclamationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run_dir = Path(self.temp.name)
        (self.run_dir / 'tensor-visual-standby.lock').touch(mode=0o600)
        self.marker = self.run_dir / 'tensor-visual-standby.json'
        self.marker.write_text('standby\n')
        self.marker.chmod(0o600)
        self.epoch = self.marker.stat().st_mtime_ns
        self.boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()

    @staticmethod
    def process(pid, *, start=111):
        return {'pid': pid, 'ppid': 1, 'pgid': pid, 'start_ticks': start,
                'comm': 'zen-bin', 'exe': '/usr/bin/zen-bin',
                'cgroup': '0::/user.slice/session-2.scope'}

    def test_real_snapshot_is_written_and_read_before_termination(self):
        module = purge.load_checkpoint_module()
        with patch.object(module, 'gpu_snapshot', return_value=[{'pid': 101, 'types': ['G']}]) as gpu, \
             patch.object(module, 'hypr_snapshot', return_value=([{'pid': 101, 'class': 'zen'}], [])), \
             patch.object(module, 'process_snapshot', return_value={101: self.process(101)}), \
             patch.object(purge, 'load_checkpoint_module', return_value=module):
            approved = purge.capture_reclamation_checkpoint(self.run_dir, self.epoch)
            again = purge.capture_reclamation_checkpoint(self.run_dir, self.epoch)
        self.assertEqual(approved, {101: 111})
        self.assertEqual(again, approved)
        gpu.assert_called_once()  # second pass reuses the initial inventory
        files = list((self.run_dir / module.CHECKPOINT_DIR).glob('*.json'))
        self.assertEqual(len(files), 1)
        self.assertEqual(stat.S_IMODE(files[0].stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(files[0].parent.stat().st_mode), 0o700)
        data = json.loads(files[0].read_text())
        self.assertEqual(data['boot_id'], self.boot_id)
        self.assertEqual(data['standby_epoch_ns'], self.epoch)
        self.assertEqual(data['purpose'], 'inventory-only')

    def test_capture_failure_prevents_discovery_and_all_signals(self):
        with patch.object(purge, 'capture_reclamation_checkpoint',
                          side_effect=purge.CheckpointUnavailable('failed')) as capture, \
             patch.object(purge, 'targets') as targets, \
             patch.object(purge, 'signal_target') as signal_target:
            with self.assertRaises(purge.CheckpointUnavailable):
                purge.reclaim(self.run_dir, self.epoch)
        capture.assert_called_once_with(self.run_dir, self.epoch)
        targets.assert_not_called()
        signal_target.assert_not_called()

    def test_checkpoint_precedes_both_normal_and_display_passes(self):
        events = []

        def capture(run_dir, epoch):
            events.append('capture')
            return {101: 111}

        def candidates(*, display_only=False, checkpoint):
            self.assertEqual(checkpoint, {101: 111})
            events.append('display' if display_only else 'clients')
            return iter([(101, 10100)])

        with patch.object(purge, 'capture_reclamation_checkpoint', side_effect=capture), \
             patch.object(purge, 'open_termination_journal'), \
             patch.object(purge, 'targets', side_effect=candidates), \
             patch.object(purge, 'signal_target', side_effect=lambda *_: events.append('TERM')), \
             patch.object(purge, 'graphics_clients', return_value=set()), \
             patch.object(purge.time, 'sleep'), \
             patch.object(purge.os, 'close'):
            purge.reclaim(self.run_dir, self.epoch)
            purge.reclaim(self.run_dir, self.epoch, display_only=True)
        self.assertEqual(events, ['capture', 'clients', 'TERM',
                                  'capture', 'display', 'TERM'])

    def test_resume_after_capture_prevents_first_signal(self):
        def capture(run_dir, epoch):
            self.marker.write_text('recovering\n')
            return {101: 111}

        with patch.object(purge, 'capture_reclamation_checkpoint', side_effect=capture), \
             patch.object(purge, 'targets', return_value=iter([(101, 10100)])), \
             patch.object(purge, 'signal_target') as send, \
             patch.object(purge.os, 'close'):
            with self.assertRaises(purge.StandbyEnded):
                purge.reclaim(self.run_dir, self.epoch)
        send.assert_not_called()

    def test_missing_gpu_process_and_modified_identity_are_excluded(self):
        proc_root = self.run_dir / 'proc'
        for pid, start in [(101, 111), (102, 222), (103, 333)]:
            directory = proc_root / str(pid)
            directory.mkdir(parents=True)
            # 3 = state; fields[19] = Linux field 22 (start_ticks).
            (directory / 'stat').write_text(f'{pid} (app) S 1 1 ' + '0 ' * 16 + f'{start}\n')
            (directory / 'comm').write_text('zen-bin\n')
            (directory / 'cgroup').write_text('0::/user.slice/session-2.scope\n')
        # PID 102 was observed but changed identity; 103 began after capture.
        approved = {101: 111, 102: 999}
        closed = []
        with patch.object(purge, 'graphics_clients', return_value={101, 102, 103}), \
             patch.object(purge.os, 'pidfd_open', side_effect=lambda pid: pid + 1000), \
             patch.object(purge.os, 'close', side_effect=closed.append):
            found = list(purge.targets(checkpoint=approved, proc_root=proc_root))
        self.assertEqual(found, [(101, 1101)])
        self.assertIn(1102, closed)
        self.assertIn(1103, closed)

    def test_corrupt_or_duplicate_checkpoint_refuses_admission(self):
        module = purge.load_checkpoint_module()
        path = self.run_dir / 'snapshot.json'
        base = {'schema': module.SCHEMA, 'purpose': 'inventory-only',
                'uid': os.geteuid(), 'boot_id': self.boot_id,
                'standby_epoch_ns': self.epoch}
        cases = [
            {'gpu_clients': 'not a list'},
            {'gpu_clients': [{'pid': 101, 'start_ticks': 1},
                             {'pid': 101, 'start_ticks': 1}]},
            {'gpu_clients': [{'pid': 101, 'start_ticks': 'wrong'}]},
            {'gpu_clients': [{'pid': True, 'start_ticks': 1}]},
            {'gpu_clients': [] , 'boot_id': 'wrong-boot-id'},
            {'gpu_clients': [] , 'standby_epoch_ns': self.epoch - 1},
        ]
        with patch.object(module, 'capture', return_value=path), \
             patch.object(purge, 'load_checkpoint_module', return_value=module):
            for overrides in cases:
                with self.subTest(overrides=overrides):
                    path.write_text(json.dumps(base | overrides))
                    path.chmod(0o600)
                    with self.assertRaises(purge.CheckpointUnavailable):
                        purge.capture_reclamation_checkpoint(self.run_dir, self.epoch)

    def test_unavailable_module_fails_closed(self):
        with patch.object(purge, 'load_checkpoint_module',
                          side_effect=FileNotFoundError('missing')):
            with self.assertRaises(purge.CheckpointUnavailable):
                purge.capture_reclamation_checkpoint(self.run_dir, self.epoch)

    def test_awake_rejected_before_any_checkpoint_loading(self):
        self.marker.unlink()
        with patch.object(purge, 'load_checkpoint_module') as load:
            with self.assertRaises(purge.StandbyEnded):
                purge.reclaim(self.run_dir, self.epoch)
        load.assert_not_called()


if __name__ == '__main__':
    unittest.main()
