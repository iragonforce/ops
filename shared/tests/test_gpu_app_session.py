"""Pre-standby session coverage. No real GPU, desktop, or app launch."""
from __future__ import annotations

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
SPEC = importlib.util.spec_from_file_location('gpu_app_session_test', CONTROL / 'gpu-app-session.py')
session = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = session
SPEC.loader.exec_module(session)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.run_dir = Path(self.tmp.name)
        (self.run_dir / 'tensor-visual-standby.lock').touch(mode=0o600)
        self.epoch = 192837465
        self.calls = []
        self.boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        self.env = {
            'WAYLAND_DISPLAY': 'wayland-1', 'HYPRLAND_INSTANCE_SIGNATURE': 'abc',
            'XDG_RUNTIME_DIR': str(self.run_dir), 'DISPLAY': ':0',
            'XDG_CURRENT_DESKTOP': 'Hyprland',
        }

    def record(self, entries, *, wallpaper_active=False):
        session.capture_pre_standby(
            run_dir=self.run_dir, desktop_context=lambda run_dir: (self.env, []),
            observe=lambda windows: entries, bar_state=lambda: False,
            wallpaper_state=lambda: wallpaper_active)
        marker = self.run_dir / 'tensor-visual-standby.json'
        marker.write_text('standby\n')
        self.epoch = marker.stat().st_mtime_ns
        session.bind_standby_epoch(self.epoch, run_dir=self.run_dir)
        marker.unlink()
        self.entries = entries
        self.journal = (self.run_dir / 'gpu-app-checkpoints'
                        / f'{self.boot}-{self.epoch}.reclamation.json')
        self.journal.write_text('{}')
        self.journal.chmod(0o600)
        return self.epoch

    def entry(self, launcher='ghostty', pid=123, klass='com.mitchellh.ghostty', comm='ghostty'):
        return {'launcher': launcher, 'pid': pid, 'start_ticks': 111,
                'comm': comm, 'exe': '/usr/bin/' + comm, 'class': klass}

    def fake_run(self, argv, **kwargs):
        self.calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, '', '')

    def fake_evidence(self, *, run_dir, epoch):
        # Invent a verified GPU signal in the same captured app group. The
        # evidence reader's strict schema/security is tested separately.
        snap = {'uid': os.geteuid(), 'boot_id': self.boot,
                'standby_epoch_ns': epoch,
                'gpu_clients': [], 'windows': [], 'applications': []}
        journal = {'entries': {}}
        for entry in self.entries:
            gid = 'process:' + entry['launcher']
            pid = entry['pid']
            ticks = entry['start_ticks']
            snap['gpu_clients'].append({
                'pid': pid, 'start_ticks': ticks, 'group_id': gid})
            snap['applications'].append({
                'id': gid, 'root_pid': pid, 'root_start_ticks': ticks})
            if entry.get('class'):
                snap['windows'].append({
                    'pid': pid, 'start_ticks': ticks,
                    'class': entry['class'], 'group_id': gid})
            journal['entries'][str(pid)] = {
                'exit_observed_at_ns': 1,
                'attempts': [{'status': 'sent'}]}
        return snap, journal

    def execute(self, *, windows=None, processes=None, alive='exited', lease=True,
                evidence_reader=None, wallpaper_restore=None):
        return session.restore_session_once(
            epoch=self.epoch, run_dir=self.run_dir, run=self.fake_run,
            lease_available=lambda: lease,
            desktop_context=lambda run_dir: (self.env, windows or []),
            process_status=lambda pid, ticks: alive,
            list_processes=lambda: processes or [],
            evidence_reader=evidence_reader or self.fake_evidence,
            wallpaper_restore=wallpaper_restore,
        )

    def test_capture_keeps_multiple_windows_and_negative_coordinates(self):
        process = {'pid': 444, 'start_ticks': 55, 'comm': 'ghostty',
                   'exe': '/usr/bin/ghostty', 'ppid': 1}
        windows = [
            {'class': 'com.mitchellh.ghostty', 'pid': 444,
             'workspace': {'id': 1, 'name': '1'}, 'monitor': 0,
             'at': [4, 61], 'size': [1714, 1375], 'floating': False},
            {'class': 'com.mitchellh.ghostty', 'pid': 444,
             'workspace': {'id': 10, 'name': '10'}, 'monitor': 1,
             'at': [-1292, 4], 'size': [1288, 2296], 'floating': False},
        ]
        with patch.object(session, '_process', return_value=process), \
             patch('pathlib.Path.iterdir', return_value=[]):
            entries = session._observed_apps(windows)
        self.assertEqual(len(entries), 1)
        self.assertEqual(len(entries[0]['windows']), 2)
        self.assertEqual(entries[0]['windows'][0]['at'], [4, 61])
        self.assertEqual(entries[0]['windows'][1]['at'], [-1292, 4])
        self.assertEqual(entries[0]['windows'][1]['monitor_id'], 1)

    def test_wallpaper_active_before_standby_is_recorded(self):
        self.record([], wallpaper_active=True)
        manifest = json.loads((self.run_dir / 'gpu-app-checkpoints'
                               / 'pre-standby-session.json').read_text())
        self.assertIs(manifest['wallpaper_was_active'], True)
        self.assertTrue(session.request_session_restore(
            self.epoch, run_dir=self.run_dir, run=self.fake_run))

    def test_wallpaper_stopped_by_gpu_job_is_started_after_wake(self):
        self.record([], wallpaper_active=True)
        service = {'active': False, 'renderer': False, 'starts': 0}
        def systemd_run(argv, **kwargs):
            self.calls.append(argv)
            if argv[:3] == ['/usr/bin/systemctl', '--user', 'is-active']:
                return subprocess.CompletedProcess(argv, 0 if service['active'] else 3)
            if argv[:3] == ['/usr/bin/systemctl', '--user', 'start']:
                service['active'] = service['renderer'] = True
                service['starts'] += 1
            return subprocess.CompletedProcess(argv, 0)
        self.fake_run = systemd_run
        def wallpaper_restore(*, run):
            session.restore_wallpaper(
                run=run, is_running=lambda: service['renderer'], sleep=lambda _: None)
        self.assertEqual(self.execute(wallpaper_restore=wallpaper_restore), 'done')
        self.assertEqual(service['starts'], 1)
        self.assertEqual(self.execute(wallpaper_restore=wallpaper_restore), 'done')
        self.assertEqual(service['starts'], 1)

    def test_wallpaper_inactive_before_standby_is_not_restarted(self):
        self.record([], wallpaper_active=False)
        self.assertFalse(session.request_session_restore(
            self.epoch, run_dir=self.run_dir, run=self.fake_run))
        self.assertEqual(self.execute(wallpaper_restore=lambda **_: self.fail(
            'Wallpaper Engine must remain off')), 'done')
        self.assertEqual(self.calls, [])

    def test_wallpaper_restart_waits_for_gpu_job_to_finish(self):
        self.record([], wallpaper_active=True)
        self.assertEqual(self.execute(
            lease=False, wallpaper_restore=lambda **_: self.fail(
                'Wallpaper restart must wait for the lease')), 'deferred')
        self.assertEqual(self.calls, [])

    def test_wallpaper_active_service_without_renderer_is_restarted(self):
        running = {'renderer': False, 'restarts': 0}
        def systemd_run(argv, **kwargs):
            if argv[:3] == ['/usr/bin/systemctl', '--user', 'is-active']:
                return subprocess.CompletedProcess(argv, 0)
            if argv[:3] == ['/usr/bin/systemctl', '--user', 'restart']:
                running['renderer'] = True
                running['restarts'] += 1
            return subprocess.CompletedProcess(argv, 0)
        session.restore_wallpaper(run=systemd_run,
                                  is_running=lambda: running['renderer'],
                                  sleep=lambda _: None)
        self.assertEqual(running['restarts'], 1)

    def test_unverifiable_wallpaper_state_blocks_standby(self):
        with self.assertRaisesRegex(RuntimeError, 'Unverified'):
            session.capture_pre_standby(
                run_dir=self.run_dir, desktop_context=lambda _: (self.env, []),
                observe=lambda _: [], wallpaper_state=lambda: None)
        self.assertFalse((self.run_dir / 'gpu-app-checkpoints'
                          / 'pre-standby-session.json').exists())

    def test_btop_window_capture_preserves_portrait_workspace(self):
        process = {'pid': 2919, 'start_ticks': 734, 'comm': 'ghostty',
                   'exe': '/usr/bin/ghostty', 'ppid': 1}
        window = {'class': 'com.btop.term', 'pid': 2919,
                  'workspace': {'id': 10, 'name': '10'}, 'monitor': 1,
                  'at': [-1292, 4], 'size': [1288, 2296], 'floating': False}
        with patch.object(session, '_process', return_value=process), \
             patch('pathlib.Path.iterdir', return_value=[]):
            entries = session._observed_apps([window])
        self.assertEqual([entry['launcher'] for entry in entries], ['btop-term'])
        self.assertEqual(entries[0]['windows'][0]['at'], [-1292, 4])
        self.assertEqual(entries[0]['windows'][0]['workspace_name'], '10')
        self.assertEqual(entries[0]['windows'][0]['monitor_id'], 1)

    def test_btop_relaunch_uses_fixed_ghostty_class_and_command(self):
        self.record([self.entry('btop-term', 2919, 'com.btop.term', 'ghostty')])
        self.assertEqual(self.execute(), 'done')
        launches = [cmd for cmd in self.calls if '/usr/bin/ghostty' in cmd]
        self.assertEqual(len(launches), 1)
        self.assertEqual(launches[0][-4:],
                         ['/usr/bin/ghostty', '--class=com.btop.term', '-e', 'btop'])
        self.calls.clear()
        self.assertEqual(self.execute(), 'done')
        self.assertEqual(self.calls, [])

    def test_btop_preserved_if_reclamation_never_happened(self):
        self.record([self.entry('btop-term', 2919, 'com.btop.term', 'ghostty')])
        self.journal.unlink()
        self.assertEqual(self.execute(), 'done')
        self.assertEqual(self.calls, [])

    def test_manifest_is_created_pre_standby_and_private(self):
        self.record([self.entry()])
        path = self.run_dir / 'gpu-app-checkpoints/pre-standby-session.json'
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        data = json.loads(path.read_text())
        self.assertEqual(data['standby_epoch_ns'], self.epoch)
        self.assertEqual(data['entries'][0]['launcher'], 'ghostty')
        self.assertNotIn('argv', path.read_text())
        self.assertTrue(session.session_present(self.epoch, run_dir=self.run_dir))
        self.assertFalse(session.session_present(self.epoch + 1, run_dir=self.run_dir))

    def test_refuse_enter_if_already_in_standby(self):
        (self.run_dir / 'tensor-visual-standby.json').write_text('standby\n')
        with self.assertRaises(RuntimeError):
            session.capture_pre_standby(run_dir=self.run_dir,
                desktop_context=lambda _: (self.env, []), observe=lambda _: [],
                wallpaper_state=lambda: False)

    def test_corrupt_or_symlink_manifest_does_not_get_reused(self):
        base = self.run_dir / 'gpu-app-checkpoints'
        base.mkdir(mode=0o700)
        path = base / 'pre-standby-session.json'
        path.symlink_to(self.run_dir / 'foreign')
        with self.assertRaises(RuntimeError):
            session.capture_pre_standby(run_dir=self.run_dir,
                desktop_context=lambda _: (self.env, []), observe=lambda _: [],
                wallpaper_state=lambda: False, bar_state=lambda: False)

    def test_no_replay_from_earlier_epoch_after_empty_new_capture(self):
        self.record([])
        self.assertFalse(session.request_session_restore(self.epoch, run_dir=self.run_dir,
                                                         run=self.fake_run))
        self.assertEqual(self.calls, [])
        req = json.loads((self.run_dir / 'gpu-app-checkpoints/restore-request.json').read_text())
        self.assertEqual(req['standby_epoch_ns'], self.epoch)

    def test_running_before_standby_and_terminated_is_launched_once(self):
        self.record([self.entry()])
        self.assertTrue(session.request_session_restore(self.epoch, run_dir=self.run_dir, run=self.fake_run))
        self.calls.clear()
        self.assertEqual(self.execute(), 'done')
        self.assertEqual(self.execute(), 'done')
        self.assertEqual(len(self.calls), 1)
        self.assertIn('/usr/bin/ghostty', self.calls[0])

    def test_wait_for_gpu_lease_then_restore(self):
        self.record([self.entry()])
        self.assertEqual(self.execute(lease=False), 'deferred')
        self.assertEqual(self.calls, [])
        self.assertEqual(self.execute(), 'done')
        self.assertEqual(len(self.calls), 1)

    def test_app_still_running_does_not_relaunch(self):
        self.record([self.entry()])
        self.assertEqual(self.execute(alive='live'), 'done')
        self.assertEqual(self.calls, [])

    def test_new_window_or_process_prevents_duplicate(self):
        self.record([self.entry()])
        self.assertEqual(self.execute(windows=[{'class': 'com.mitchellh.ghostty'}]), 'done')
        self.assertEqual(self.execute(processes=[{'launcher': 'ghostty'}]), 'done')
        self.assertEqual(self.calls, [])

    def test_no_gpu_reclamation_does_not_resurrect_exited_application(self):
        self.record([self.entry()])
        self.journal.unlink()
        self.assertEqual(self.execute(), 'done')
        self.assertEqual(self.calls, [])

    def test_gpu_helper_exit_matches_original_window_group(self):
        self.record([self.entry()])
        snap, journal = self.fake_evidence(run_dir=self.run_dir, epoch=self.epoch)
        root = self.entries[0]
        helper = root['pid'] + 5000
        snap['gpu_clients'] = [{
            'pid': helper, 'start_ticks': 999,
            'group_id': snap['applications'][0]['id']}]
        journal['entries'] = {str(helper): {
            'exit_observed_at_ns': 8, 'attempts': [{'status': 'sent'}]}}
        self.assertEqual(session._reclaimed_launchers(
            {'uid': os.geteuid(), 'boot_id': self.boot,
             'standby_epoch_ns': self.epoch, 'entries': self.entries},
            snap, journal), {'ghostty'})

    def test_no_signal_or_no_confirmed_exit_denies_relaunch(self):
        self.record([self.entry()])
        snap, journal = self.fake_evidence(run_dir=self.run_dir, epoch=self.epoch)
        journal['entries'][str(self.entries[0]['pid'])]['exit_observed_at_ns'] = None
        self.assertEqual(session._reclaimed_launchers(
            {'uid': os.geteuid(), 'boot_id': self.boot,
             'standby_epoch_ns': self.epoch, 'entries': self.entries},
            snap, journal), set())
        journal['entries'][str(self.entries[0]['pid'])]['exit_observed_at_ns'] = 8
        journal['entries'][str(self.entries[0]['pid'])]['attempts'] = [{'status': 'intent'}]
        self.assertEqual(session._reclaimed_launchers(
            {'uid': os.geteuid(), 'boot_id': self.boot,
             'standby_epoch_ns': self.epoch, 'entries': self.entries},
            snap, journal), set())

    def test_unrelated_gpu_group_and_stale_epoch_cannot_relaunch(self):
        self.record([self.entry()])
        snap, journal = self.fake_evidence(run_dir=self.run_dir, epoch=self.epoch)
        snap['gpu_clients'][0]['group_id'] = 'unrelated'
        record = {'uid': os.geteuid(), 'boot_id': self.boot,
                  'standby_epoch_ns': self.epoch, 'entries': self.entries}
        self.assertEqual(session._reclaimed_launchers(record, snap, journal), set())
        snap['standby_epoch_ns'] += 1
        with self.assertRaisesRegex(RuntimeError, 'not this standby session'):
            session._reclaimed_launchers(record, snap, journal)

    def test_unrelated_killed_helper_group_does_not_restart_app(self):
        self.record([self.entry()])
        snap, journal = self.fake_evidence(run_dir=self.run_dir, epoch=self.epoch)
        own = self.entries[0]
        helper = own['pid'] + 9000
        snap['gpu_clients'] = [{
            'pid': helper, 'start_ticks': 999,
            'group_id': 'process:another-app'}]
        snap['applications'].append({
            'id': 'process:another-app', 'root_pid': helper,
            'root_start_ticks': 999})
        journal['entries'] = {str(helper): {
            'exit_observed_at_ns': 8, 'attempts': [{'status': 'sent'}]}}
        record = {'uid': os.geteuid(), 'boot_id': self.boot,
                  'standby_epoch_ns': self.epoch, 'entries': self.entries}
        self.assertEqual(session._reclaimed_launchers(record, snap, journal), set())

    def test_openrgb_gui_capture_can_restore_without_restarting_server(self):
        self.record([self.entry('openrgb-client', 999, 'OpenRGB', 'openrgb')])
        self.assertEqual(self.execute(alive='live'), 'done')
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][-5:], ['--', '/usr/bin/openrgb', '--gui', '--client', '127.0.0.1:6742'])

    def test_openrgb_gui_already_present_does_not_relaunch(self):
        self.record([self.entry('openrgb-client', 999, 'OpenRGB', 'openrgb')])
        self.assertEqual(self.execute(windows=[{'class': 'OpenRGB'}]), 'done')
        self.assertEqual(self.calls, [])

    def test_manual_closed_wallpaper_never_capture_or_launch(self):
        self.assertNotIn('linux-wallpaperengine', session.TRAY_COMM)
        self.assertNotIn('openrgb', session.TRAY_COMM)
        self.assertNotIn('explorer.exe', session.TRAY_COMM)
        self.record([])
        self.assertEqual(self.execute(), 'done')
        self.assertEqual(self.calls, [])

    def test_future_standby_invalidates_past_session_epoch(self):
        self.record([self.entry()])
        self.record([])
        self.assertEqual(self.execute(), 'done')
        self.assertEqual(self.calls, [])

    def test_standby_race_refuses_all_launches(self):
        self.record([self.entry()])
        (self.run_dir / 'tensor-visual-standby.json').write_text('standby\n')
        with self.assertRaises(RuntimeError):
            self.execute()
        self.assertEqual(self.calls, [])

    def test_fixed_class_captures_no_arbitrary_commands(self):
        with patch.object(session, '_process', return_value={
                'pid': 444, 'start_ticks': 55, 'comm': 'ghostty',
                'exe': '/usr/bin/ghostty', 'ppid': 1}), \
             patch('pathlib.Path.iterdir', return_value=[]):
            out = session._observed_apps([
                {'class': 'some-adversarial-class', 'pid': 444, 'title': 'rm -rf /'},
                {'class': 'com.mitchellh.ghostty', 'pid': 444, 'title': 'sensitive info'},
            ])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]['launcher'], 'ghostty')
        self.assertNotIn('title', out[0])

    def test_legacy_worker_is_cancelled_on_new_session_request(self):
        self.record([self.entry()])
        self.assertTrue(session.request_session_restore(self.epoch, run_dir=self.run_dir,
                                                        run=self.fake_run))
        path = self.run_dir / 'gpu-app-checkpoints/restore-request.json'
        self.assertEqual(json.loads(path.read_text())['standby_epoch_ns'], self.epoch)
        self.assertEqual(self.calls[0][-3:], ['--run', '--standby-epoch', str(self.epoch)])


if __name__ == '__main__':
    unittest.main()
