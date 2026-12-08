"""Stage 4: restoration eligibility only; tests never launch desktop applications."""
from __future__ import annotations

import copy
import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest

CONTROL = Path(__file__).resolve().parents[2] / 'hosts/tensor/files/.local/share/tensor-control'
SPEC = importlib.util.spec_from_file_location('gpu_app_restore_stage4', CONTROL / 'gpu-app-restore.py')
restore = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(restore)


class RestorePlanningTests(unittest.TestCase):
    def setUp(self):
        self.boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        self.epoch = 1234567890
        self.gid = 'process:101:111'
        self.snapshot = {
            'schema': 1, 'purpose': 'inventory-only', 'boot_id': self.boot_id,
            'standby_epoch_ns': self.epoch, 'uid': os.geteuid(),
            'gpu_clients': [{'pid': 101, 'start_ticks': 111, 'group_id': self.gid,
                             'types': ['G']}],
            'applications': [{'id': self.gid, 'root_pid': 101,
                              'root_start_ticks': 111, 'root_comm': 'ghostty',
                              'root_exe': '/usr/bin/ghostty', 'protected': False,
                              'unit': None, 'windows': ['0xa'], 'gpu_pids': [101]}],
            'windows': [{'group_id': self.gid, 'class': 'com.mitchellh.ghostty',
                         'address': '0xa', 'workspace_id': 2, 'monitor_name': 'DP-5'}],
        }
        self.journal = {
            'schema': 1, 'purpose': 'reclamation-evidence-only',
            'boot_id': self.boot_id, 'standby_epoch_ns': self.epoch, 'uid': os.geteuid(),
            'entries': {'101': {'start_ticks': 111, 'attempts': [
                {'signal': 'SIGTERM', 'status': 'sent', 'intent_at_ns': 1, 'sent_at_ns': 2}],
                'exit_observed_at_ns': 3}},
        }

    def plan(self, *, state='exited', current=None, lease=True, awake=True):
        return restore.plan_restore(self.snapshot, self.journal,
                                    identity_status=lambda pid, ticks: state,
                                    current_windows=[] if current is None else current,
                                    lease_ready=lease, desktop_awake=awake)

    def test_verified_terminated_main_process_is_candidate(self):
        self.assertEqual(self.plan(), [{
            'group_id': self.gid, 'launcher': 'ghostty', 'action': 'candidate',
            'reason': 'eligible'}])

    def test_active_lease_defers(self):
        self.assertEqual(self.plan(lease=False)[0]['reason'], 'managed_gpu_busy')

    def test_standby_is_not_safe_to_restore(self):
        self.assertEqual(self.plan(awake=False)[0]['reason'], 'desktop_not_awake')

    def test_new_window_with_same_class_prevents_duplicate(self):
        self.assertEqual(self.plan(current=[{'class': 'com.mitchellh.ghostty'}])[0]['reason'],
                         'already_running')

    def test_original_process_still_alive_prevents_duplicate(self):
        self.assertEqual(self.plan(state='live')[0]['reason'], 'root_alive_or_unverified')

    def test_unknown_process_state_fails_closed(self):
        self.assertEqual(self.plan(state='unknown')[0]['reason'], 'root_alive_or_unverified')

    def test_helper_only_exit_cannot_restart_parent(self):
        self.snapshot['gpu_clients'].append({'pid': 102, 'start_ticks': 222,
                                              'group_id': self.gid, 'types': ['G']})
        self.journal['entries'].pop('101')
        self.journal['entries']['102'] = {'start_ticks': 222, 'attempts': [
            {'signal': 'SIGTERM', 'status': 'sent', 'intent_at_ns': 4, 'sent_at_ns': 5}],
            'exit_observed_at_ns': 6}
        self.assertEqual(self.plan()[0]['reason'], 'helper_only')

    def test_intent_without_exit_never_becomes_candidate(self):
        self.journal['entries']['101']['exit_observed_at_ns'] = None
        self.assertEqual(self.plan(), [])

    def test_no_matching_allowlisted_executable_is_not_candidate(self):
        self.snapshot['applications'][0]['root_exe'] = '/tmp/ghostty'
        self.assertEqual(self.plan()[0]['reason'], 'unsupported_or_supervised')
        self.assertIsNone(self.plan()[0]['launcher'])

    def test_supervised_wallpaper_not_relaunched_as_application(self):
        self.snapshot['applications'][0].update({
            'unit': 'wallpaper-engine-sync.service',
            'root_comm': 'linux-wallpaper', 'root_exe': '/usr/bin/linux-wallpaperengine'})
        self.assertEqual(self.plan()[0]['reason'], 'unsupported_or_supervised')

    def test_xwayland_protected_even_if_fake_allowlist_match(self):
        self.snapshot['applications'][0]['protected'] = True
        self.assertEqual(self.plan()[0]['reason'], 'unsupported_or_supervised')

    def test_zen_launcher_requires_exact_class_and_exe(self):
        self.snapshot['applications'][0].update(root_comm='zen-bin',
            root_exe='/opt/zen-browser-bin/zen-bin')
        self.snapshot['windows'][0]['class'] = 'zen'
        self.assertEqual(self.plan()[0]['launcher'], 'zen-browser')
        self.snapshot['windows'][0]['class'] = 'zen-helper'
        self.assertEqual(self.plan()[0]['reason'], 'unsupported_or_supervised')

    def test_does_not_expose_saved_argv_or_title(self):
        self.snapshot['windows'][0]['title'] = 'private title'
        self.snapshot['applications'][0]['root_argv'] = 'secrets'
        output = json.dumps(self.plan())
        self.assertNotIn('secrets', output)
        self.assertNotIn('private title', output)


class EvidenceReadingTests(unittest.TestCase):
    def setUp(self):
        RestorePlanningTests.setUp(self)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.run_dir = Path(temporary.name)
        self.directory = self.run_dir / restore.DIRECTORY
        self.directory.mkdir(mode=0o700)
        self.inventory_file = self.directory / f'{self.boot_id}-{self.epoch}.json'
        self.journal_file = self.directory / f'{self.boot_id}-{self.epoch}.reclamation.json'
        self.write()

    def write(self):
        for path, obj in ((self.inventory_file, self.snapshot),
                          (self.journal_file, self.journal)):
            path.write_text(json.dumps(obj))
            path.chmod(0o600)

    def read(self):
        return restore.read_evidence(run_dir=self.run_dir, epoch=self.epoch)

    def test_valid_private_evidence_is_readable_after_wake(self):
        got_snapshot, got_journal = self.read()
        self.assertEqual(got_snapshot, self.snapshot)
        self.assertEqual(got_journal, self.journal)

    def test_missing_or_corrupt_evidence_refused(self):
        self.journal_file.unlink()
        with self.assertRaises(restore.RestoreError):
            self.read()
        self.write()
        self.journal_file.write_text('{garbage')
        with self.assertRaises(restore.RestoreError):
            self.read()

    def test_symlink_or_public_file_refused(self):
        self.journal_file.chmod(0o644)
        with self.assertRaises(restore.RestoreError):
            self.read()
        self.journal_file.unlink()
        self.journal_file.symlink_to(self.inventory_file)
        with self.assertRaises(restore.RestoreError):
            self.read()

    def test_symlink_directory_refused(self):
        self.directory.rename(self.run_dir / 'real')
        self.directory.symlink_to(self.run_dir / 'real')
        with self.assertRaises(restore.RestoreError):
            self.read()

    def test_boot_and_epoch_mismatches_refused(self):
        with self.assertRaises(restore.RestoreError):
            restore.read_evidence(run_dir=self.run_dir, epoch=self.epoch,
                                  boot_id='00000000-0000-0000-0000-000000000000')
        self.journal['standby_epoch_ns'] += 1
        self.write()
        with self.assertRaises(restore.RestoreError):
            self.read()

    def test_unverified_journal_identity_refused(self):
        self.journal['entries']['101']['start_ticks'] = 999
        self.write()
        with self.assertRaises(restore.RestoreError):
            self.read()

    def test_exit_without_sent_signal_refused(self):
        self.journal['entries']['101']['attempts'][0]['status'] = 'intent'
        self.journal['entries']['101']['attempts'][0]['sent_at_ns'] = None
        self.write()
        with self.assertRaises(restore.RestoreError):
            self.read()

    def test_duplicate_gpu_client_refused(self):
        self.snapshot['gpu_clients'].append(copy.deepcopy(self.snapshot['gpu_clients'][0]))
        self.write()
        with self.assertRaises(restore.RestoreError):
            self.read()

    def test_read_does_not_create_missing_checkpoint_directory(self):
        self.inventory_file.unlink()
        self.journal_file.unlink()
        self.directory.rmdir()
        with self.assertRaises(restore.RestoreError):
            self.read()
        self.assertFalse(self.directory.exists())


if __name__ == '__main__':
    unittest.main()
