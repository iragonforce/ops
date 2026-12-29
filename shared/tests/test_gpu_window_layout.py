"""Stage 9: pure layout matching and Lua dispatch assembly (no live compositor)."""
import importlib.util
from pathlib import Path
import sys
import unittest
from contextlib import contextmanager
from types import SimpleNamespace

PATH = (Path(__file__).resolve().parents[2] /
        'hosts/tensor/files/.local/share/tensor-control/gpu-window-layout.py')
spec = importlib.util.spec_from_file_location('gpu_layout_tests', PATH)
layout = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = layout
spec.loader.exec_module(layout)


class LayoutTests(unittest.TestCase):
    def saved(self, **updates):
        w = {'class': 'com.mitchellh.ghostty', 'workspace_name': '1',
             'monitor_name': 'DP-5', 'at': [4, 61], 'size': [1714, 1375],
             'floating': False, 'fullscreen': 0}
        w.update(updates)
        return w

    def test_lua_workspace_placement_addresses_target_without_focus(self):
        cmds = layout.commands(self.saved(), {'address': '0x1234'})
        self.assertIn('monitor = "DP-5"', cmds[0])
        self.assertIn('workspace = "1"', cmds[1])
        self.assertIn('address:0x1234', cmds[1])
        self.assertNotIn(' x = ', ' '.join(cmds))  # Tile positions are layout-managed.

    def test_geometry_correction_keeps_inactive_dynamic_workspace_alive(self):
        saved = self.saved(workspace_name='20', floating=True)
        current = dict(address='0x1234', workspace={'name': '20'}, monitor=1)
        ops = ' '.join(layout.commands(saved, current, {1: 'DP-5'}))
        self.assertNotIn('monitor =', ops)
        self.assertNotIn('workspace =', ops)
        self.assertIn('resize(', ops)
        self.assertIn('x = 4, y = 61', ops)

    def test_floating_negative_coordinates_and_size(self):
        cmds = layout.commands(self.saved(monitor_name='DP-3', workspace_name='10',
                        floating=True, at=[-1292, 4], size=[1288, 2296]),
                        {'address': '0xa1b2'})
        self.assertTrue(any('x = -1292, y = 4' in s for s in cmds))
        self.assertTrue(any('x = 1288, y = 2296' in s for s in cmds))
        self.assertTrue(any('action = "enable"' in s for s in cmds))

    def test_multiple_windows_match_by_workspace_not_list_order(self):
        saved = [self.saved(), self.saved(workspace_name='10', monitor_name='DP-3')]
        clients = [
            {'class': 'com.mitchellh.ghostty', 'address': '0x1111',
             'workspace': {'name': '10'}},
            {'class': 'com.mitchellh.ghostty', 'address': '0x2222',
             'workspace': {'name': '1'}},
        ]
        matches = layout.match_windows(saved, clients)
        self.assertEqual([client['address'] for _, client in matches],
                         ['0x2222', '0x1111'])
        self.assertEqual(layout.match_windows(saved, clients[:1]), [])
        self.assertEqual(layout.match_windows(saved, clients + clients[:1]), [])

    def test_multiwindow_placement_refuses_ambiguous_workspaces(self):
        saved = [self.saved(), self.saved(workspace_name='10')]
        no_workspace = [
            {'class': 'com.mitchellh.ghostty', 'address': '0x1111'},
            {'class': 'com.mitchellh.ghostty', 'address': '0x2222'},
        ]
        self.assertEqual(layout.match_windows(saved, no_workspace), [])
        same_workspace = [
            {'class': 'com.mitchellh.ghostty', 'address': '0x1111',
             'workspace': {'name': '1'}},
            {'class': 'com.mitchellh.ghostty', 'address': '0x2222',
             'workspace': {'name': '1'}},
        ]
        self.assertEqual(layout.match_windows(saved, same_workspace), [])
        duplicate_original = [self.saved(), self.saved(at=[100, 200])]
        different_clients = [
            {'class': 'com.mitchellh.ghostty', 'address': '0x1111',
             'workspace': {'name': '1'}},
            {'class': 'com.mitchellh.ghostty', 'address': '0x2222',
             'workspace': {'name': '10'}},
        ]
        self.assertEqual(layout.match_windows(duplicate_original, different_clients), [])

    def test_single_window_can_be_repositioned_from_wrong_workspace(self):
        saved = [self.saved()]
        clients = [{'class': 'com.mitchellh.ghostty', 'address': '0x1111',
                    'workspace': {'name': '10'}}]
        self.assertEqual(len(layout.match_windows(saved, clients)), 1)

    def test_unattempted_and_untrusted_saved_values_refused(self):
        entry = {'launcher': 'ghostty', 'windows': [self.saved()]}
        self.assertEqual(layout.expected_layout([entry], set()), [])
        self.assertEqual(len(layout.expected_layout([entry], {'ghostty'})), 1)
        with self.assertRaises(ValueError):
            layout.expected_layout([{'launcher': 'ghostty', 'windows':
                                    [self.saved(workspace_name='1;rm -rf /')]}], {'ghostty'})

    def test_apply_uses_only_hyprctl_eval_after_verified_wake(self):
        events = []
        saved = self.saved(monitor_name=None)
        client = {'class': saved['class'], 'address': '0x1234'}
        @contextmanager
        def awake(_run_dir, *, ready_epoch=None):
            yield
        manifest = {'standby_epoch_ns': 444, 'captured_at_ns': 999,
                    'boot_id': 'test-boot', 'uid': 1000,
                    'entries': [{'launcher': 'ghostty', 'windows': [saved]}]}
        dispatch = {'standby_epoch_ns': 444, 'captured_at_ns': 999,
                    'boot_id': 'test-boot', 'uid': 1000, 'attempted': ['ghostty'], 'accepted': ['ghostty']}
        restore = SimpleNamespace(_awake_guard=awake, _lease_available=lambda: True,
            _read_private_json=lambda _: dispatch,
            _desktop_context=lambda _: ({'WAYLAND_DISPLAY': 'wayland-1'},
                [client]))
        session = SimpleNamespace(restore_module=lambda: restore,
            _read_session=lambda *_: manifest,
            _dispatch_file=lambda *_: '/tmp/dispatch')
        def fake_run(command, **kwargs):
            events.append(command)
            client.update(workspace={'name': '1'}, fullscreen=0, floating=False)
            return SimpleNamespace(stdout='ok')
        result = layout.apply(444, run_dir=Path('/tmp'), session=session,
                              run=fake_run, sleep=lambda _: None, rounds=2)
        self.assertEqual(result, 'done')
        self.assertTrue(events)
        self.assertTrue(all(command[:2] == ['/usr/bin/hyprctl', 'eval'] for command in events))

    def test_busy_lease_never_dispatches_layout(self):
        @contextmanager
        def awake(_run_dir, *, ready_epoch=None):
            yield
        restore = SimpleNamespace(_awake_guard=awake, _lease_available=lambda: False)
        session = SimpleNamespace(restore_module=lambda: restore)
        self.assertEqual(layout.apply(444, run_dir=Path('/tmp'), session=session,
                        run=lambda *a, **kw: self.fail('unexpected command'), rounds=1),
                         'deferred')

    def test_special_workspace_fullscreen_and_no_shell(self):
        cmds = layout.commands(self.saved(workspace_name='special:dolphin-warm',
                        floating=True, fullscreen=2), {'address': '0xf123'})
        self.assertTrue(any('special:dolphin-warm' in cmd for cmd in cmds))
        self.assertTrue(any('fullscreen' in cmd for cmd in cmds))
        self.assertTrue(all(cmd.startswith('hl.dispatch(hl.dsp.window.') for cmd in cmds))


if __name__ == '__main__':
    unittest.main()
