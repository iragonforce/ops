"""Stage 5: all side effects are injected; never touch the running desktop."""
from __future__ import annotations

from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

CONTROL = Path(__file__).resolve().parents[2] / 'hosts/tensor/files/.local/share/tensor-control'
SPEC = importlib.util.spec_from_file_location('gpu_app_restore_executor', CONTROL / 'gpu-app-restore.py')
restore = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = restore
SPEC.loader.exec_module(restore)


class ExecTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run_dir = Path(self.temp.name)
        self.base = self.run_dir / 'gpu-app-checkpoints'
        self.base.mkdir(mode=0o700)
        self.epoch = 11111111
        self.boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        self.gid = 'process:101:111'
        self.snapshot = {
            'schema': 1, 'purpose': 'inventory-only', 'uid': os.geteuid(),
            'boot_id': self.boot, 'standby_epoch_ns': self.epoch,
            'gpu_clients': [{'pid': 101, 'start_ticks': 111, 'group_id': self.gid,
                             'types': ['G']}],
            'applications': [{'id': self.gid, 'root_pid': 101, 'root_start_ticks': 111,
                              'root_comm': 'ghostty', 'root_exe': '/usr/bin/ghostty',
                              'protected': False, 'unit': None, 'windows': ['0x1'],
                              'gpu_pids': [101]}],
            'windows': [{'group_id': self.gid, 'class': 'com.mitchellh.ghostty',
                         'address': '0x1', 'workspace_id': 2, 'monitor_name': 'DP-5'}],
        }
        self.journal = {
            'schema': 1, 'purpose': 'reclamation-evidence-only',
            'uid': os.geteuid(), 'boot_id': self.boot, 'standby_epoch_ns': self.epoch,
            'entries': {'101': {'start_ticks': 111, 'attempts': [{
                'signal': 'SIGTERM', 'status': 'sent', 'intent_at_ns': 1,
                'sent_at_ns': 2}], 'exit_observed_at_ns': 3}},
        }
        self._save(self.base / f'{self.boot}-{self.epoch}.json', self.snapshot)
        self._save(self.base / f'{self.boot}-{self.epoch}.reclamation.json', self.journal)
        self.standby_lock = self.run_dir / 'tensor-visual-standby.lock'
        self.standby_lock.touch(mode=0o600)
        self.invocations = []

    @staticmethod
    def _save(path, data):
        path.write_text(json.dumps(data))
        path.chmod(0o600)

    def fake_run(self, argv, **kwargs):
        self.invocations.append(argv)
        return subprocess.CompletedProcess(argv, 0, '', '')

    @staticmethod
    def fake_context(_run_dir):
        return ({'WAYLAND_DISPLAY': 'wayland-1', 'HYPRLAND_INSTANCE_SIGNATURE': 'abc',
                 'XDG_RUNTIME_DIR': '/run/user/1000', 'DISPLAY': ':0',
                 'XDG_CURRENT_DESKTOP': 'Hyprland'}, [])

    def request(self):
        return restore.request_restore(self.epoch, run_dir=self.run_dir, run=self.fake_run)

    def execute(self, *, allowed=True, context=None):
        return restore.run_restore_once(epoch=self.epoch, run_dir=self.run_dir,
                                        run=self.fake_run, lease_available=lambda: allowed,
                                        desktop_context=context or self.fake_context,
                                        identity_status=lambda pid, start: 'exited')

    def test_request_is_async_fixed_command_and_private(self):
        self.assertTrue(self.request())
        argv = self.invocations[0]
        self.assertEqual(argv[:4], ['/usr/bin/systemd-run', '--user', '--no-block', '--collect'])
        self.assertIn('--property=Restart=on-failure', argv)
        self.assertEqual(argv[-3:], ['--run', '--standby-epoch', str(self.epoch)])
        status = self.base / 'restore-request.json'
        self.assertEqual(status.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(status.read_text())['standby_epoch_ns'], self.epoch)

    def test_missing_evidence_is_noop_without_launch(self):
        (self.base / f'{self.boot}-{self.epoch}.json').unlink()
        (self.base / f'{self.boot}-{self.epoch}.reclamation.json').unlink()
        self.assertFalse(self.request())
        self.assertEqual(self.invocations, [])
        self.assertEqual(json.loads((self.base / 'restore-request.json').read_text())['standby_epoch_ns'], self.epoch)

    def test_empty_new_wake_cancels_previous_request(self):
        self.request()
        self.invocations.clear()
        later = self.epoch + 1
        self.assertFalse(restore.request_restore(later, run_dir=self.run_dir,
                                                 run=self.fake_run))
        with self.assertRaises(restore.SupersededRestore):
            self.execute()
        self.assertEqual(self.invocations, [])

    def test_startup_gate_is_read_only_and_checks_lease(self):
        with patch.object(restore, 'RUN_DIR', self.run_dir), \
                patch.object(restore, '_lease_available', return_value=True):
            self.assertEqual(restore.main(['--startup-admit']), 0)
            (self.run_dir / 'tensor-visual-standby.json').symlink_to('missing')
            self.assertEqual(restore.main(['--startup-admit']), 75)
        (self.run_dir / 'tensor-visual-standby.json').unlink()
        with patch.object(restore, 'RUN_DIR', self.run_dir), \
                patch.object(restore, '_lease_available', return_value=False):
            self.assertEqual(restore.main(['--startup-admit']), 75)
        self.assertEqual(self.invocations, [])

    def test_incomplete_evidence_does_not_launch(self):
        (self.base / f'{self.boot}-{self.epoch}.reclamation.json').unlink()
        with self.assertRaises(restore.RestoreError):
            self.request()
        self.assertEqual(self.invocations, [])

    def test_request_rejects_standby(self):
        (self.run_dir / 'tensor-visual-standby.json').write_text('standby\n')
        with self.assertRaises(restore.RestoreError):
            self.request()
        self.assertEqual(self.invocations, [])

    def test_restore_deferred_until_lease_normal(self):
        self.request()
        self.invocations.clear()
        self.assertEqual(self.execute(allowed=False), 'deferred')
        self.assertEqual(self.invocations, [])
        self.assertFalse(restore._dispatch_path(self.run_dir, self.epoch).exists())
        self.assertEqual(self.execute(), 'done')
        self.assertEqual(len(self.invocations), 1)
        self.assertIn('/usr/bin/ghostty', self.invocations[0])
        self.assertNotIn('0x1', ' '.join(self.invocations[0]))

    def test_second_restore_is_idempotent(self):
        self.request()
        self.invocations.clear()
        self.assertEqual(self.execute(), 'done')
        self.assertEqual(self.execute(), 'done')
        self.assertEqual(len(self.invocations), 1)
        status = json.loads(restore._dispatch_path(self.run_dir, self.epoch).read_text())
        self.assertEqual(status['attempted'], [self.gid])

    def test_crash_after_reservation_does_not_retry(self):
        self.request()
        self.invocations.clear()
        def fail_run(argv, **kwargs):
            raise subprocess.CalledProcessError(1, argv)
        self.assertEqual(restore.run_restore_once(epoch=self.epoch, run_dir=self.run_dir,
            run=fail_run, lease_available=lambda: True, desktop_context=self.fake_context,
            identity_status=lambda pid, ticks: 'exited'), 'done')
        self.assertEqual(self.execute(), 'done')
        self.assertEqual(self.invocations, [])

    def test_new_window_suppresses_duplicate(self):
        self.request()
        self.invocations.clear()
        context = lambda run_dir: (self.fake_context(run_dir)[0],
                                   [{'class': 'com.mitchellh.ghostty'}])
        self.assertEqual(self.execute(context=context), 'done')
        self.assertEqual(self.invocations, [])

    def test_helper_only_or_running_parent_does_not_launch(self):
        self.request()
        self.invocations.clear()
        self.journal['entries']['101']['exit_observed_at_ns'] = None
        self._save(self.base / f'{self.boot}-{self.epoch}.reclamation.json', self.journal)
        self.assertEqual(self.execute(), 'done')
        self.assertEqual(self.invocations, [])

    def test_stale_epoch_request_refuses(self):
        self.request()
        self.invocations.clear()
        newer = {'schema': 1, 'uid': os.geteuid(), 'boot_id': self.boot,
                 'standby_epoch_ns': self.epoch + 1}
        self._save(self.base / 'restore-request.json', newer)
        with self.assertRaises(restore.SupersededRestore):
            self.execute()
        self.assertEqual(self.invocations, [])
        with patch.object(restore, 'run_restore_once', side_effect=restore.SupersededRestore()):
            self.assertEqual(restore._run_cli(self.epoch), 0)

    def test_standby_race_blocks_relaunch(self):
        self.request()
        self.invocations.clear()
        (self.run_dir / 'tensor-visual-standby.json').write_text('standby\n')
        with self.assertRaises(restore.RestoreError):
            self.execute()
        self.assertEqual(self.invocations, [])

    def test_symlink_dispatch_state_refuses(self):
        self.request()
        self.invocations.clear()
        state = restore._dispatch_path(self.run_dir, self.epoch)
        state.symlink_to(self.base / 'restore-request.json')
        with self.assertRaises(restore.RestoreError):
            self.execute()
        self.assertEqual(self.invocations, [])

    def test_protected_and_unsupported_groups_never_launch(self):
        self.snapshot['applications'][0]['protected'] = True
        self._save(self.base / f'{self.boot}-{self.epoch}.json', self.snapshot)
        self.request()
        self.invocations.clear()
        self.assertEqual(self.execute(), 'done')
        self.assertEqual(self.invocations, [])

    def test_launch_command_uses_fixed_executable(self):
        argv = restore._launch_command('zen-browser', self.gid, self.epoch,
                                       self.fake_context(self.run_dir)[0])
        self.assertEqual(argv[-2:], ['--', '/usr/bin/zen-browser'])
        with self.assertRaises(restore.RestoreError):
            restore._launch_command('untrusted', self.gid, self.epoch,
                                    self.fake_context(self.run_dir)[0])


if __name__ == '__main__':
    unittest.main()
