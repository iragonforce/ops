"""The wake hook is exercised without importing OpenRGB or touching a real seat."""
from __future__ import annotations

import ast
import fcntl
import json
import os
import pathlib
import stat
from pathlib import Path
import shlex
import subprocess
import tempfile
import types
import unittest
from unittest.mock import Mock

SRC = Path(__file__).resolve().parents[2] / 'hosts/tensor/files/.local/share/tensor-control/visual-standby.py'
TREE = ast.parse(SRC.read_text())


def _private_json(path, data):
    path.write_text(json.dumps(data) + '\n')
    path.chmod(0o600)


def isolate(name: str, bindings: dict):
    node = next(node for node in TREE.body if isinstance(node, ast.FunctionDef) and node.name == name)
    module = ast.Module(body=[node], type_ignores=[])
    code = compile(ast.fix_missing_locations(module), str(SRC), 'exec')
    namespace = dict(bindings)
    # The source function is isolated, so provide its non-GPU dependencies.
    namespace.setdefault('hub_profile_if_active',
                         lambda profile: namespace['rgb'].hub_profile(profile))
    namespace.setdefault('restore_default_profile', lambda: namespace['rgb'].saved_profile('Default'))
    namespace.setdefault('os', os)
    namespace.setdefault('json', json)
    namespace.setdefault('pathlib', pathlib)
    namespace.setdefault('stat', stat)
    namespace.setdefault('save_json', _private_json)
    exec(code, namespace)
    return namespace[name]


class WakeHookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run_dir = Path(self.temp.name)
        self.marker = self.run_dir / 'tensor-visual-standby.json'
        self.marker.write_text('standby\n')
        self.epoch = self.marker.stat().st_mtime_ns

    def test_profile_requires_fresh_color_readback_or_cli_fallback(self):
        rgb = Mock()
        probe, sender = Mock(), Mock()
        probe.devices = [types.SimpleNamespace(name='fixture', metadata=types.SimpleNamespace(serial=''),
                         colors=[types.SimpleNamespace(red=0, green=0, blue=255)])]
        sdk = Mock(side_effect=[sender, probe, OSError('offline')])
        profile = Mock()
        profile.home.return_value = self.run_dir
        path = self.run_dir / '.config/OpenRGB/profiles/Default.json'
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'controllers': [{'name': 'fixture', 'colors': [16711680]}]}))
        clock = Mock(monotonic=Mock(return_value=0))
        restore = isolate('restore_default_profile', dict(rgb=rgb, OpenRGBClient=sdk, time=clock,
                          pathlib=types.SimpleNamespace(Path=profile), sys=__import__('sys')))
        restore()
        sender.load_profile.assert_called_once_with('Default')
        probe.disconnect.assert_called_once()
        rgb.saved_profile.assert_not_called()
        restore()
        rgb.saved_profile.assert_called_once_with('Default')

    def test_epoch_saved_before_marker_is_rewritten(self):
        operations = []
        func = isolate('restore_standby', {
            'MARKER': self.marker, 'RUN': self.run_dir, 'gpu_power': lambda x: operations.append(('gpu',x)),
            'cpu_power': lambda x: operations.append(('cpu',x)),
            'resume_wallpapers': lambda: operations.append('wallpapers'),
            'wake_displays': lambda: operations.append('displays'),
            'rgb': types.SimpleNamespace(saved_profile=lambda x: operations.append(('rgb',x)),
                                         hub_profile=lambda x: operations.append(('hub',x))),
            'sys': __import__('sys'),
        })
        self.assertEqual(func(), self.epoch)
        self.assertFalse(self.marker.exists())
        self.assertFalse((self.run_dir / 'tensor-visual-standby-recovery.json').exists())
        self.assertIn('displays', operations)

    def test_failed_display_recovery_retains_marker_and_no_completed_epoch(self):
        func = isolate('restore_standby', {
            'MARKER': self.marker, 'RUN': self.run_dir,
            'gpu_power': lambda x: None, 'cpu_power': lambda x: None,
            'resume_wallpapers': lambda: None,
            'wake_displays': lambda: (_ for _ in ()).throw(RuntimeError('missing display')),
            'rgb': types.SimpleNamespace(saved_profile=lambda x: None, hub_profile=lambda x: None),
            'sys': __import__('sys'),
        })
        with self.assertRaises(RuntimeError):
            func()
        self.assertEqual(self.marker.read_text(), 'recovering\n')

    def test_failed_wake_preserves_epoch_for_successful_retry(self):
        attempts = {'display': 0}
        def display():
            attempts['display'] += 1
            if attempts['display'] == 1:
                raise RuntimeError('temporary DPMS failure')
        func = isolate('restore_standby', {
            'MARKER': self.marker, 'RUN': self.run_dir,
            'gpu_power': lambda action: None,
            'cpu_power': lambda action: None,
            'resume_wallpapers': lambda: None,
            'wake_displays': display,
            'rgb': types.SimpleNamespace(saved_profile=lambda x: None,
                                         hub_profile=lambda x: None),
            'sys': __import__('sys'),
        })
        with self.assertRaisesRegex(RuntimeError, 'temporary DPMS failure'):
            func()
        record = self.run_dir / 'tensor-visual-standby-recovery.json'
        self.assertEqual(self.marker.read_text(), 'recovering\n')
        self.assertEqual(json.loads(record.read_text())['epoch_ns'], self.epoch)
        self.assertEqual(record.stat().st_mode & 0o777, 0o600)
        self.assertEqual(func(), self.epoch)
        self.assertFalse(self.marker.exists())
        self.assertFalse(record.exists())
        self.assertEqual(attempts['display'], 2)

    def test_recovering_record_from_other_boot_is_refused(self):
        self.marker.write_text('recovering\n')
        record = self.run_dir / 'tensor-visual-standby-recovery.json'
        _private_json(record, {'version': 1, 'uid': os.geteuid(),
                               'boot_id': 'other-boot', 'epoch_ns': self.epoch})
        func = isolate('restore_standby', {
            'MARKER': self.marker, 'RUN': self.run_dir,
            'gpu_power': lambda action: self.fail('GPU touched'),
            'cpu_power': lambda action: self.fail('CPU touched'),
            'resume_wallpapers': lambda: None, 'wake_displays': lambda: None,
            'rgb': types.SimpleNamespace(saved_profile=lambda x: None,
                                         hub_profile=lambda x: None),
            'sys': __import__('sys'),
        })
        with self.assertRaisesRegex(RuntimeError, 'Invalid standby recovery epoch'):
            func()
        self.assertEqual(self.marker.read_text(), 'recovering\n')

    def test_resume_requests_work_after_lock_released(self):
        app = Mock()
        operations = []
        def restore(*, on_ready=None):
            self.marker.unlink()
            operations.append('awake')
            return self.epoch
        def request(*args, **kwargs):
            # The resume lock must no longer be held exclusively.
            with (self.run_dir / 'tensor-visual-standby.lock').open('rb') as f:
                fcntl.flock(f.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            operations.append('queued')
        app.request_restore.side_effect = request
        app.session_present.return_value = False
        desktop = Mock()
        desktop.dispatch.side_effect = lambda expr: operations.append('audio')
        func = isolate('main', {
            'os': __import__('os'), 'fcntl': fcntl, 'RUN': self.run_dir,
            'MARKER': self.marker,
            'rgb': types.SimpleNamespace(STATE=self.run_dir),
            'restore_standby': restore, 'module': lambda name: app,
            'subprocess': subprocess, 'desktop': desktop,
            'pathlib': __import__('pathlib'), 'json': json, 'shlex': shlex,
            'sys': __import__('sys'),
        })
        func('resume')
        app.request_restore.assert_called_once_with(self.epoch, run_dir=self.run_dir)
        self.assertEqual(operations, ['awake', 'queued', 'audio'])

    def test_no_request_when_recovery_epoch_unavailable(self):
        app = Mock()
        app.session_present.return_value = False
        func = isolate('main', {
            'os': __import__('os'), 'fcntl': fcntl, 'RUN': self.run_dir,
            'MARKER': self.marker,
            'rgb': types.SimpleNamespace(STATE=self.run_dir),
            'restore_standby': lambda **kw: None,
            'module': lambda name: app,
            'subprocess': subprocess, 'desktop': Mock(),
            'pathlib': __import__('pathlib'), 'json': json, 'shlex': shlex,
            'sys': __import__('sys'),
        })
        func('resume')
        app.request_restore.assert_not_called()


    def test_enter_captures_running_apps_before_dpms_off(self):
        operations = []
        session = types.SimpleNamespace(
            capture_pre_standby=lambda **kw: operations.append('capture'),
            bind_standby_epoch=lambda epoch, **kw: operations.append('bind'))
        desktop = types.SimpleNamespace(dispatch=lambda expr: operations.append('dpms-off'))
        func = isolate('main', {
            'os': __import__('os'), 'fcntl': fcntl, 'RUN': self.run_dir,
            'MARKER': self.marker,
            'rgb': types.SimpleNamespace(STATE=self.run_dir,
                saved_profile=lambda x: operations.append('rgb-off'),
                hub_profile=lambda x: operations.append('hub-off')),
            'cpu_power': lambda x: operations.append('cpu-off'),
            'gpu_power': lambda x: operations.append('gpu-off'),
            'desktop': desktop, 'module': lambda _: session,
            'restore_standby': Mock(), 'wake_gpu_queue': lambda: operations.append('queue'),
            'sys': __import__('sys'),
        })
        self.marker.unlink()
        func('enter')
        self.assertEqual(operations, [
            'capture', 'dpms-off', 'rgb-off', 'hub-off', 'cpu-off', 'gpu-off', 'bind', 'queue'])
        self.assertEqual(self.marker.read_text(), 'standby\n')

    def test_resume_prefers_session_and_invalidates_legacy_inside_lock(self):
        operations = []
        session = Mock()
        session.session_present.return_value = True
        def supersede(epoch, **kwargs):
            # This function runs under the exclusive standby lock; it must
            # complete before a stale worker could acquire the shared lock.
            operations.append('supersede')
            self.assertEqual(epoch, self.epoch)
        session.supersede_legacy_restore.side_effect = supersede
        session.request_session_restore.side_effect = lambda epoch, **kw: operations.append('session-request')
        old = Mock()
        def restore(*, on_ready=None):
            self.marker.unlink()
            operations.append('awake')
            return self.epoch
        func = isolate('main', {
            'os': __import__('os'), 'fcntl': fcntl, 'RUN': self.run_dir,
            'MARKER': self.marker, 'rgb': types.SimpleNamespace(STATE=self.run_dir),
            'restore_standby': restore,
            'module': lambda name: session if name == 'gpu-app-session' else old,
            'subprocess': subprocess, 'desktop': Mock(),
            'pathlib': __import__('pathlib'), 'json': json, 'shlex': shlex,
            'sys': __import__('sys'),
        })
        func('resume')
        self.assertEqual(operations, ['awake', 'supersede', 'session-request'])
        old.request_restore.assert_not_called()


if __name__ == '__main__':
    unittest.main()
