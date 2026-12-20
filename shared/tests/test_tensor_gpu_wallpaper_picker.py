"""Exercise picker transforms and retry state without Steam or display access."""
import ast
from pathlib import Path
from typing import Any
import unittest
from unittest.mock import Mock

BIN = Path(__file__).resolve().parents[2] / 'hosts/tensor/files/.local/bin'


def load(script, name, scope):
    path = BIN / ('wallpaper-engine-' + script)
    function = next(n for n in ast.parse(path.read_text()).body
                    if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module([function], type_ignores=[]), str(path), 'exec'), scope)
    return scope[name]


class PickerTests(unittest.TestCase):
    def test_supported_builds_and_ambiguous_input(self):
        patch = load('browser', 'patch_picker', {})
        for owner, bridge, item in [('W', 'j', 'o'), ('D', 'L', 'r')]:
            source = (f'{owner}.browserSettings;{bridge}.callDeferred("browseWallpaperObject",'
                      '"selectWallpaper",e.file,t,e.overridetype);'
                      f'case"dbl":{item}&&"folder"==={item}.type||{owner}.callbackOk(!0)')
            result = patch(source)
            self.assertEqual(result, patch(result))
            self.assertIn(owner + '.browserSettings.linuxwallpaperselections[t]={file:e.file}', result)
            self.assertNotIn('callDeferred', result)
            for bad in [source * 2, source.split('case')[0], result.replace('linux-picker-keep-open', '')]:
                with self.assertRaises(SystemExit):
                    patch(bad)

    def test_single_retry_preserves_running_fallback(self):
        launch = Mock(return_value=None)
        clock = Mock()
        clock.monotonic.return_value = 0
        old = {'args': ['fallback'], 'process': Mock()}
        old['process'].poll.return_value = None
        env: dict[str, Any] = dict(children={'DP-5': old}, time=clock, running=True,
                   STANDBY=Mock(exists=Mock(return_value=False)), rejected={}, retry_once={},
                   missing_layers=set(), repair_after={}, REPAIR_DELAY=30, repair_layer=Mock(),
                   launch=launch, choices=Mock(return_value={'DP-5': ['desired']}),
                   hypr_outputs=Mock(return_value={}))
        reconcile = load('sync', 'reconcile', env)
        for now, count in [(0, 1), (29, 1), (30, 2), (90, 2)]:
            clock.monotonic.return_value = now
            reconcile({}, {}, [{'name': 'DP-5', 'dpmsStatus': True}])
            self.assertEqual(launch.call_count, count)
            self.assertIs(env['children']['DP-5'], old)
        env['choices'].return_value = {'DP-5': ['new']}
        launch.return_value = True
        reconcile({}, {}, [{'name': 'DP-5', 'dpmsStatus': True}])
        self.assertEqual(launch.call_count, 3)
        self.assertFalse(env['retry_once'])
