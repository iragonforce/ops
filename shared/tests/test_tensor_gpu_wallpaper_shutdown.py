"""Verify the deployed wallpaper supervisor's renderer shutdown contract."""

import importlib.machinery
import importlib.util
from pathlib import Path
import subprocess
import tempfile
from typing import Any
import unittest
from unittest.mock import Mock, patch


SOURCE = (Path(__file__).resolve().parents[2] /
          'hosts/tensor/files/.local/bin/wallpaper-engine-sync')


class WallpaperShutdownTest(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        loader = importlib.machinery.SourceFileLoader('wallpaper_shutdown_fixture', str(SOURCE))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        assert spec is not None
        self.supervisor: Any = importlib.util.module_from_spec(spec)
        with patch.object(Path, 'home', return_value=Path(home)):
            loader.exec_module(self.supervisor)
        self.supervisor.STANDBY = Path(home) / 'standby'

    def test_shutdown_signals_both_renderers_before_waiting_on_one_deadline(self):
        actions = []
        for index in (1, 2):
            proc, log = Mock(), Mock()
            proc.poll.return_value = None
            proc.terminate.side_effect = lambda index=index: actions.append(('term', index))
            proc.kill.side_effect = lambda index=index: actions.append(('kill', index))

            def wait(timeout=None, *, index=index):
                actions.append(('wait', index, timeout))
                if timeout is not None:
                    raise subprocess.TimeoutExpired('renderer', timeout)

            proc.wait.side_effect = wait
            log.close.side_effect = lambda index=index: actions.append(('close', index))
            self.supervisor.children[str(index)] = {'process': proc, 'log': log}

        with patch.object(self.supervisor.time, 'monotonic', side_effect=[0, 0, 5]):
            self.supervisor.stop_all()

        self.assertEqual(actions, [
            ('term', 1), ('term', 2),
            ('wait', 1, 5), ('kill', 1), ('wait', 1, None), ('close', 1),
            ('wait', 2, 0), ('kill', 2), ('wait', 2, None), ('close', 2),
        ])
        self.assertEqual(self.supervisor.children, {})

    def test_wake_repairs_only_awake_renderer_missing_its_layer(self):
        sync = self.supervisor
        outputs = [{'name': 'DP-3', 'dpmsStatus': True},
                   {'name': 'DP-5', 'dpmsStatus': True}]
        selections = {'DP-3': ['three'], 'DP-5': ['five']}
        sync.children = {name: {'args': args, 'process': Mock(pid=pid, poll=Mock(return_value=None))}
                         for pid, (name, args) in enumerate(selections.items(), start=1)}
        layers = {'DP-3': {'levels': {'0': [{'pid': 1}]}}}
        with (patch.object(sync, 'choices', return_value=selections),
              patch.object(sync, 'hypr_outputs', return_value=layers) as ipc,
              patch.object(sync, 'launch', return_value=None) as launch,
              patch.object(sync.time, 'monotonic', return_value=100)):
            sync.STANDBY.touch()
            sync.reconcile({}, {}, outputs)
            ipc.assert_not_called()
            sync.STANDBY.unlink()
            sync.reconcile({}, {}, outputs)
            launch.assert_not_called()
            outputs[1]['dpmsStatus'] = False
            sync.reconcile({}, {}, outputs)
            outputs[1]['dpmsStatus'] = True
            sync.reconcile({}, {}, outputs)
            launch.assert_not_called()
            sync.reconcile({}, {}, outputs)
            launch.assert_called_once_with('DP-5', ['five'], repair=True)
            sync.reconcile({}, {}, outputs)
            self.assertEqual(launch.call_count, 1)
            self.assertEqual(sync.repair_after, {'DP-5': 130})
            layers['DP-5'] = {'levels': {'0': [{'pid': 2}]}}
            sync.reconcile({}, {}, outputs)
            self.assertEqual(sync.repair_after, {})
            self.assertEqual(sync.missing_layers, set())

    def test_verified_cold_resume_waits_only_for_mapped_layer(self):
        sync = self.supervisor
        (sync.STATE / 'project.json').write_text('{}')
        args = ['renderer', '--bg', str(sync.STATE)]
        sync.last_good['DP-5'] = args
        process = Mock(pid=12, poll=Mock(return_value=None))
        layers = {'DP-5': {'levels': {'0': [{'pid': 12}]}}}
        with (patch.object(sync.subprocess, 'Popen', return_value=process),
              patch.object(sync, 'hypr_outputs', side_effect=[[], [{'name': 'DP-5', 'dpmsStatus': True}], {}, layers]),
              patch.object(sync.time, 'sleep') as sleep):
            result = sync.launch('DP-5', args)
            self.assertIs(result['process'], process)
            self.assertEqual([v.args[0] for v in sleep.call_args_list], [.1, .1, .1])
            result['log'].close()

    def test_link_drop_does_not_poison_selection_or_notify(self):
        sync = self.supervisor
        with (patch.object(sync, 'hypr_outputs', return_value=[]),
              patch.object(sync.time, 'sleep') as sleep,
              patch.object(sync.subprocess, 'Popen') as spawn,
              patch.object(sync.subprocess, 'run') as notify):
            with self.assertRaises(sync.OutputUnavailable):
                sync.launch('DP-3', ['renderer'])
            self.assertEqual(sleep.call_count, 25)
            spawn.assert_not_called()
            notify.assert_not_called()
            self.assertFalse(sync.rejected)

    def test_unavailable_layer_query_does_not_launch_renderers(self):
        sync = self.supervisor
        with (patch.object(sync, 'choices', return_value={'DP-3': ['three']}),
              patch.object(sync, 'hypr_outputs', side_effect=subprocess.TimeoutExpired('hyprctl', 3)),
              patch.object(sync, 'launch') as launch):
            with self.assertRaises(subprocess.TimeoutExpired):
                sync.reconcile({}, {}, [{'name': 'DP-3', 'dpmsStatus': True}])
            launch.assert_not_called()
