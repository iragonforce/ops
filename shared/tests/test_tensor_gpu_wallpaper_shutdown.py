"""Verify the deployed wallpaper supervisor's renderer shutdown contract."""

import importlib.machinery
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch


SOURCE = (Path(__file__).resolve().parents[2] /
          'hosts/tensor/files/.local/bin/wallpaper-engine-sync')


class WallpaperShutdownTest(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        loader = importlib.machinery.SourceFileLoader('wallpaper_shutdown_fixture', str(SOURCE))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        self.supervisor = importlib.util.module_from_spec(spec)
        with patch.object(Path, 'home', return_value=Path(home)):
            loader.exec_module(self.supervisor)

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
