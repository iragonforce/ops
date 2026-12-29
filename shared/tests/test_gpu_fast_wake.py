"""Offline wake timeline: real private records/locks, no host operations."""
import ast
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import pathlib
import shlex
import stat
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

CONTROL = Path(__file__).resolve().parents[2] / 'hosts/tensor/files/.local/share/tensor-control'


def load(name):
    spec = importlib.util.spec_from_file_location(name, CONTROL / (name + '.py'))
    assert spec and spec.loader
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


session = load('gpu-app-session')
layout = load('gpu-window-layout')


class FastWakeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.marker = self.root / 'tensor-visual-standby.json'
        self.marker.write_text('standby\n')
        self.epoch = self.marker.stat().st_mtime_ns
        self.base = self.root / 'gpu-app-checkpoints'
        self.base.mkdir(mode=0o700)
        self.identity = dict(uid=os.geteuid(), boot_id=session._boot(), standby_epoch_ns=self.epoch)
        self.stem = session._boot() + '-' + str(self.epoch)
        self.restore = session.restore_module()
        self.window = {'class': 'com.mitchellh.ghostty', 'at': [-1200, 80], 'size': [850, 700],
                       'monitor_name': 'DP-3', 'workspace_name': '11', 'floating': True,
                       'fullscreen': 0, 'fullscreen_client': 0}
        self.entry = dict(pid=301, start_ticks=50, launcher='ghostty', comm='ghostty',
                          exe='/usr/bin/ghostty', windows=[self.window], **{'class': self.window['class']})
        self.record = dict(self.identity, schema=1, captured_at_ns=111, entries=[self.entry],
                           wallpaper_was_active=False)
        self.save(session.SESSION, self.record)
        self.save(self.stem + '.json', dict(self.identity, schema=1, purpose='inventory-only',
            applications=[dict(id='a', root_pid=301, root_start_ticks=50, windows=['0x1234'], gpu_pids=[301])],
            windows=[dict(self.window, pid=301, start_ticks=50, group_id='a')],
            gpu_clients=[dict(pid=301, start_ticks=50, group_id='a')]))
        self.journal: dict = dict(self.identity, schema=1, purpose='reclamation-evidence-only', entries={
            '301': dict(start_ticks=50, exit_observed_at_ns=3, attempts=[
                dict(status='sent', signal='SIGTERM', intent_at_ns=1, sent_at_ns=2)])})
        self.save(self.stem + '.reclamation.json', self.journal)
        self.env = dict(XDG_RUNTIME_DIR=str(self.root), WAYLAND_DISPLAY='wayland-1',
                        DISPLAY=':0', XDG_CURRENT_DESKTOP='Hyprland', HYPRLAND_INSTANCE_SIGNATURE='mock')
        self.events = []
        self.lease = True
        self.lights_fail = False
        self.display_fail = False
        self.results = []
        self.clients = []
        self.processes = []
        self.commands = []
        self.launch_fail = False
        # Mirror the private controller lock even under inherited scratch ACLs.
        (self.root / 'tensor-visual-standby.lock').touch(mode=0o600)
        self.calls = []

    def save(self, name, data):
        self.restore._atomic_json(self.base / name, data)

    def manager(self, cmd, **kw):
        self.calls.append(cmd)
        if cmd[-1] == session.BAR_UNIT:
            if 'is-active' in cmd:
                return subprocess.CompletedProcess(cmd, 3 if 'bar' not in self.events else 0)
            self.assertEqual(cmd[2:4], ['--no-block', 'start'])
            self.events.append('bar')
            return subprocess.CompletedProcess(cmd, 0)
        if any(s.startswith('--unit=gpu-session-restore-') for s in cmd):
            self.events.append('queue')
            self.results.append(self.worker())
        elif any(s.startswith('--unit=gpu-app-launch-') for s in cmd):
            self.events.append('app')
            if self.launch_fail:
                raise subprocess.CalledProcessError(1, cmd)
        elif any(s.startswith('--unit=gpu-window-layout-') for s in cmd):
            self.events.append('layout')
        else:
            self.fail('unexpected process request')
        return subprocess.CompletedProcess(cmd, 0, '', '')

    def worker(self):
        return session.restore_session_once(epoch=self.epoch, run_dir=self.root,
            run=self.manager, lease_available=lambda: self.lease,
            desktop_context=lambda _: (self.env, self.clients), process_status=lambda *_: 'exited',
            list_processes=lambda: self.processes, wallpaper_restore=lambda **kw: self.events.append('wallpaper'))

    def controller(self):
        def display():
            self.events.append('display')
            if self.display_fail:
                raise RuntimeError('display fault')

        def lights(_):
            self.events.append('lighting')
            if self.lights_fail:
                raise RuntimeError('lighting fault')

        # Isolate only pure control flow. Never import the real desktop/RGB.
        tree = ast.parse((CONTROL / 'visual-standby.py').read_text())
        tree.body = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                     and n.name in ('save_json', 'main', 'restore_standby')]
        request = session.request_session_restore
        ns: dict = dict(globals(), RUN=self.root, MARKER=self.marker,
                  rgb=SimpleNamespace(STATE=self.root, saved_profile=lights),
                  desktop=SimpleNamespace(dispatch=lambda _: self.events.append('audio')),
                  gpu_power=lambda _: self.events.append('gpu'), cpu_power=lambda _: self.events.append('cpu'),
                  wake_displays=display, restore_default_profile=lambda: lights('Default'), resume_wallpapers=lambda: None,
                  hub_profile_if_active=lambda _: self.events.append('hub'), module=lambda _: session)
        exec(compile(tree, 'offline-controller', 'exec'), ns)
        old_mask = os.umask(0o077)
        try:
            with patch.object(session, 'request_session_restore',
                              lambda *a, **k: request(*a, run=self.manager, **k)):
                ns['main']('resume')
        finally:
            os.umask(old_mask)

    def test_existing_foreground_dolphin_is_not_adopted(self):
        self.entry.update(launcher='dolphin', comm='dolphin', exe='/usr/bin/dolphin')
        self.window['class'] = self.entry['class'] = 'org.kde.dolphin'
        self.save(session.SESSION, self.record)
        self.clients = [{'class': 'org.kde.dolphin', 'pid': 802, 'address': '0x9999',
                         'workspace': {'name': '7'}}]
        self.processes = [{'pid': 802, 'launcher': 'dolphin'}]
        self.controller()
        self.assertNotIn('app', self.events)
        self.assertNotIn('layout', self.events)

    def test_visible_steam_helper_is_not_a_game_or_tray_only_record(self):
        process = dict(pid=302, comm='steamwebhelper', start_ticks=21, exe='/usr/bin/steamwebhelper')
        windows = [dict(self.window, pid=302, workspace={'name': '2', 'id': 2}, **{'class': name})
                   for name in ('steam', 'steam_app_1234', 'other')]
        with patch.object(session, '_process', return_value=process), patch.object(Path, 'iterdir', return_value=[]):
            entries = session._observed_apps(windows)
        self.assertEqual([e['launcher'] for e in entries], ['steam'])
        self.assertEqual(len(entries[0]['windows']), 1)
        self.assertEqual(entries[0]['windows'][0]['workspace_name'], '2')

    def test_no_hidden_dolphin_in_inventory(self):
        process = dict(pid=302, comm='dolphin', start_ticks=21, exe='/usr/bin/dolphin')
        client = {'class': 'org.kde.dolphin', 'pid': 302, 'workspace': {'name': 'special:dolphin-warm'}}
        with patch.object(session, '_process', return_value=process), patch.object(Path, 'iterdir', return_value=[]):
            self.assertEqual(session._observed_apps([client]), [])
            client.update(workspace={'name': '2'}, hidden=True)
            self.assertEqual(session._observed_apps([client]), [])

    def test_already_correct_geometry_needs_no_dispatch(self):
        client = dict(self.window, monitor=9, workspace={'name': '11'}, fullscreenClient=0)
        self.assertTrue(layout.placed(self.window, client, {9: 'DP-3'}))
        self.assertFalse(layout.placed(self.window, client, {9: 'DP-5'}))
        client['size'] = [999, 777]
        self.assertFalse(layout.placed(self.window, client, {9: 'DP-3'}))

    def test_cli_retries_lease_in_fraction_of_second(self):
        with patch.object(session, 'restore_session_once', side_effect=['deferred','done']), \
             patch.object(session.time, 'sleep') as sleep:
            self.assertEqual(session.main(['--run','--standby-epoch',str(self.epoch)]), 0)
        sleep.assert_called_once_with(0.4)

    def test_no_exit_evidence_is_not_authority(self):
        self.journal['entries']['301']['exit_observed_at_ns'] = None
        self.save(self.stem + '.reclamation.json', self.journal)
        self.controller()
        self.assertNotIn('app', self.events)
        self.assertNotIn('layout', self.events)

    def test_first_launch_precedes_lighting_and_wallpaper(self):
        self.record['wallpaper_was_active'] = True
        self.save(session.SESSION, self.record)
        self.controller()
        self.assertEqual(self.events, ['gpu', 'cpu', 'display', 'queue', 'app', 'layout', 'lighting', 'hub', 'audio'])
        self.assertEqual(self.results, ['lighting'])
        self.assertEqual(self.worker(), 'done')
        self.assertEqual(self.events[-1], 'wallpaper')
        self.assertEqual(self.events.count('app'), 1)
        self.assertEqual(self.events.count('layout'), 1)

    def test_bar_queues_before_apps_and_lighting_only_once(self):
        self.save(session.SESSION, dict(self.record, bar_was_active=True))
        self.controller()
        self.worker()
        self.assertLess(self.events.index('bar'), self.events.index('app'))
        self.assertLess(self.events.index('bar'), self.events.index('lighting'))
        self.assertEqual(self.events.count('bar'), 1)

    def test_active_job_blocks_even_the_bar(self):
        self.save(session.SESSION, dict(self.record, bar_was_active=True))
        self.lease = False
        self.controller()
        self.assertNotIn('bar', self.events)
        self.lease = True
        self.worker()
        self.assertIn('bar', self.events)

    def test_no_journal_does_not_start_apps_or_move_windows(self):
        (self.base / (self.stem + '.reclamation.json')).unlink()
        self.controller()
        self.assertEqual(self.calls, [])
        self.assertFalse(self.marker.exists())

    def test_wallpaper_only_is_not_app_permission(self):
        (self.base / (self.stem + '.reclamation.json')).unlink()
        self.record['wallpaper_was_active'] = True
        self.save(session.SESSION, self.record)
        self.controller()
        self.assertIn('wallpaper', self.events)
        self.assertNotIn('app', self.events)
        self.assertNotIn('layout', self.events)

    def test_active_job_defers_until_release(self):
        self.lease = False
        self.controller()
        self.assertEqual(self.results, ['deferred'])
        self.assertNotIn('app', self.events)
        self.lease = True
        self.assertEqual(self.worker(), 'done')
        self.assertIn('app', self.events)

    def test_display_failure_defers_and_retry_preserves_identity(self):
        self.display_fail = True
        with self.assertRaises(RuntimeError):
            self.controller()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.marker.read_text().strip(), 'recovering')
        self.display_fail = False
        self.controller()
        self.assertEqual(self.events.count('app'), 1)

    def test_failed_lighting_revokes_ready_without_duplicate_after_retry(self):
        self.lights_fail = True
        with self.assertRaises(RuntimeError):
            self.controller()
        self.assertTrue(self.marker.exists())
        with self.assertRaises(RuntimeError):
            self.worker()
        self.lights_fail = False
        self.controller()
        self.assertEqual(self.events.count('app'), 1)
        self.assertEqual(self.events.count('layout'), 1)

    def test_reserved_launch_failure_cannot_authorize_layout(self):
        self.launch_fail = True
        self.controller()
        self.worker()
        self.assertEqual(self.events.count('app'), 1)
        self.assertNotIn('layout', self.events)

    def test_btop_does_not_replace_main_terminal(self):
        self.clients = [{'class': 'com.btop.term', 'pid': 887}]
        self.processes = [{'pid': 887, 'launcher': 'ghostty'}]
        self.controller()
        self.assertEqual(self.events.count('app'), 1)

    def test_unrelated_recovering_marker_is_not_a_permit(self):
        self.marker.write_text('recovering\n')
        recovery = self.root / 'tensor-visual-standby-recovery.json'
        data = dict(version=1, uid=os.geteuid(), boot_id=session._boot(), epoch_ns=self.epoch,
                    desktop_ready_ns=self.marker.stat().st_mtime_ns)
        for field, value in [('epoch_ns', self.epoch+1), ('uid', os.geteuid()+1),
                             ('desktop_ready_ns', 1), ('boot_id', 'wrong')]:
            recovery.write_text(json.dumps({**data, field: value}))
            recovery.chmod(0o600)
            with self.assertRaises(RuntimeError):
                self.worker()
        self.assertFalse(self.calls)

    def layout(self, *, acknowledge=True):
        self.controller()
        client = {'class': self.window['class'], 'address': '0x8888', 'workspace': {'name': '3'},
                  'floating': False, 'monitor': 0, 'fullscreen': 2, 'fullscreenClient': 2}
        checks = []
        def desk(_):
            checks.append(1)
            if len(checks) == 1:
                return self.env, []
            if acknowledge and self.commands:
                client.update(workspace={'name': '11'}, floating=True, at=[-1200, 80], size=[850,700],
                              monitor=7, fullscreen=0, fullscreenClient=0)
            return self.env, [client]
        def compositor(cmd, **kw):
            if cmd[1:] == ['-j', 'monitors']:
                return SimpleNamespace(stdout='[{"name":"DP-3","id":7}]')
            self.assertEqual(cmd[:2], ['/usr/bin/hyprctl', 'eval'])
            self.commands.append(cmd[-1])
            return SimpleNamespace(stdout='ok')
        with patch.object(session, 'restore_module', return_value=self.restore), \
             patch.object(self.restore, '_lease_available', return_value=True), \
             patch.object(self.restore, '_desktop_context', desk):
            return layout.apply(self.epoch, run_dir=self.root, session=session, run=compositor,
                                sleep=lambda _: None, rounds=6)

    def test_steam_replaced_after_apparent_success_and_dpms_flap(self):
        self.controller()
        self.window.update({'class': 'steam', 'steam_main': True, 'monitor_name': 'DP-5',
                            'workspace_name': '20', 'at': [5, 63]})
        self.entry.update({'class': 'steam', 'launcher': 'steam'})
        self.save(session.SESSION, self.record)
        self.save(self.stem + '.session-dispatch.json', dict(self.identity, captured_at_ns=111,
                  attempted=['steam'], accepted=['steam']))
        now = [0.0]
        good = dict(self.window, title='Steam', workspace={'name': '20'}, monitor=0,
                    address='0x1111', fullscreenClient=0)
        bad = dict(good, monitor=1, address='0x2222')
        self.assertFalse(layout.match_windows([self.window], [dict(good, title='Loading')]))

        def desk(_):
            return self.env, [good if now[0] < 1 else bad]

        def compositor(cmd, **kw):
            if cmd[1] == '-j':
                return SimpleNamespace(stdout=json.dumps([
                    dict(name='DP-5', id=0, dpmsStatus=not 1 <= now[0] < 2),
                    dict(name='DP-3', id=1, dpmsStatus=True)]))
            self.assertGreaterEqual(now[0], 2)
            self.assertIn('workspace.move', cmd[-1])
            self.commands.append(cmd[-1])
            bad['monitor'] = 0
            return SimpleNamespace(stdout='ok')

        with patch.object(session, 'restore_module', return_value=self.restore), \
             patch.object(self.restore, '_lease_available', return_value=True), \
             patch.object(self.restore, '_desktop_context', desk), \
             patch.object(layout.time, 'monotonic', lambda: now[0]):
            result = layout.apply(self.epoch, run_dir=self.root, session=session, run=compositor,
                                  sleep=lambda t: now.__setitem__(0, now[0] + t))
        self.assertEqual(result, 'done')
        self.assertEqual(len(self.commands), 1)
        self.assertGreaterEqual(now[0], 5)

    def test_delayed_mapping_connector_renumber_and_negative_geometry(self):
        self.assertEqual(self.layout(), 'done')
        ops = ' '.join(self.commands)
        for expect in ('internal = 0', 'monitor = "DP-3"', 'workspace = "11"',
                       'action = "enable"', 'x = -1200, y = 80', 'x = 850, y = 700'):
            self.assertIn(expect, ops)
        self.assertNotIn('focus(', ops)

    def test_eval_ok_without_changed_geometry_is_partial(self):
        self.assertEqual(self.layout(acknowledge=False), 'partial')

    def test_reclaim_only_parked_dolphin_not_an_independent_window(self):
        self.entry.update(launcher='dolphin', comm='dolphin', exe='/usr/bin/dolphin')
        self.window['class'] = self.entry['class'] = 'org.kde.dolphin'
        self.save(session.SESSION, self.record)
        self.clients = [{'class': 'org.kde.dolphin', 'pid': 802, 'address': '0x9999',
                         'workspace': {'name': 'special:dolphin-warm'}}]
        self.processes = [{'pid': 802, 'launcher': 'dolphin'}]
        self.controller()
        self.assertNotIn('app', self.events)
        self.assertIn('layout', self.events)


if __name__ == '__main__':
    unittest.main()
