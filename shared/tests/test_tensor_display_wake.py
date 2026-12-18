"""Exercise bounded DPMS wake without a live compositor or sleeping displays."""
import json
from pathlib import Path
import runpy
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


SOURCE = (Path(__file__).resolve().parents[2] /
          'hosts/tensor/files/.local/share/tensor-control/desktop.py')


class DisplayWakeTest(unittest.TestCase):
    def setUp(self):
        with patch.object(subprocess, 'check_output', return_value='[{"time":0,"instance":"test","wl_socket":"fake"}]'):
            module = runpy.run_path(str(SOURCE))
        self.wake = module['wake_stable']
        self.wake_if_off = module['wake_if_off']
        self.center = module['ultrawide_center']
        self.elapsed = 0.0
        self.bar = Mock()
        self.dispatch = Mock()
        self.log = Mock()
        self.marker = Mock(return_value=False)
        self.hypr = Mock()
        self.wake.__globals__.update(time=SimpleNamespace(monotonic=lambda: self.elapsed, sleep=self.advance),
                                     bars=self.bar, dispatch=self.dispatch, power_log=self.log,
                                     STANDBY=SimpleNamespace(exists=self.marker), hypr=self.hypr)

    def advance(self, delta):
        self.elapsed += delta

    @staticmethod
    def outputs(main=True, secondary=True):
        return json.dumps([{'name': 'DP-5', 'dpmsStatus': main},
                           {'name': 'DP-3', 'dpmsStatus': secondary},
                           {'name': 'FALLBACK', 'dpmsStatus': False}])

    def test_first_readback_on_but_daemon_turns_display_off_again(self):
        self.hypr.side_effect = lambda *_: self.outputs(secondary=not (10 <= self.elapsed < 12))
        self.wake()
        self.dispatch.assert_called_once_with('hl.dsp.dpms({action="on"})')
        self.bar.assert_called_once_with()
        self.assertGreaterEqual(self.elapsed, 27)
        self.assertIn('result=stable attempts=1', self.log.call_args.args[0])

    def test_total_failure_stops_after_four_requests(self):
        self.hypr.return_value = self.outputs(False, False)
        with self.assertRaisesRegex(RuntimeError, 'did not stay awake'):
            self.wake()
        self.assertEqual(self.dispatch.call_count, 4)
        self.bar.assert_not_called()
        self.assertLess(self.elapsed, 35)

    def test_new_standby_cancels_without_touching_outputs_or_bar(self):
        self.marker.side_effect = lambda: self.elapsed >= 3
        self.hypr.return_value = self.outputs()
        self.wake()
        self.dispatch.assert_not_called()
        self.bar.assert_not_called()
        self.assertIn('reason=new-standby', self.log.call_args.args[0])

    def test_awake_ctrl_l_does_not_dispatch_even_with_fallback_output(self):
        self.hypr.return_value = self.outputs()
        self.wake_if_off()
        self.hypr.assert_called_once_with('-j', 'monitors', 'all')
        self.dispatch.assert_not_called()
        self.bar.assert_not_called()

    def test_failed_ipc_does_not_count_as_a_successful_sample(self):
        def probe(*_):
            if 13 <= self.elapsed < 14:
                raise subprocess.TimeoutExpired('hyprctl', 1)
            return self.outputs()
        self.hypr.side_effect = probe
        self.wake()
        self.dispatch.assert_not_called()
        self.bar.assert_called_once_with()
        self.assertGreaterEqual(self.elapsed, 29)

    @staticmethod
    def ultrawide(awake=True):
        return {'name': 'DP-5', 'width': 3440, 'height': 1440, 'dpmsStatus': awake,
                'x': 0, 'y': 0, 'scale': 1, 'transform': 0}

    def test_resume_centers_cursor_again_only_after_ultrawide_reconnects(self):
        def sample(*args):
            if args[-1] == 'cursorpos':
                return '{"x":1720,"y":720}'
            return json.dumps([self.ultrawide(not (3 <= self.elapsed < 5)),
                               {'name': 'DP-3', 'width': 3840, 'height': 2160, 'dpmsStatus': True}])
        self.hypr.side_effect = sample
        self.wake(resume_cursor=True)
        moves = [call.args[0] for call in self.dispatch.call_args_list if 'cursor.move' in call.args[0]]
        self.assertEqual(moves, ['hl.dsp.cursor.move({x=1720,y=720})'] * 2)
        self.bar.assert_called_once_with()

    def test_ordinary_wake_never_moves_cursor(self):
        self.hypr.return_value = json.dumps([self.ultrawide()])
        self.wake()
        self.dispatch.assert_not_called()

    def test_center_uses_logical_geometry_and_never_falls_back_to_other_display(self):
        target = dict(self.ultrawide(), x=-720, y=100, scale=2, transform=1)
        self.assertEqual(self.center([target]), ('DP-5', -360, 960))
        self.assertIsNone(self.center([dict(target, disabled=True), self.ultrawide(False),
                                       {'width': 3840, 'height': 2160, 'dpmsStatus': True}]))
