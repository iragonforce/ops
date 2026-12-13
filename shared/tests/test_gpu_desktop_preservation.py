"""No-kill admission policy. All external services, NVIDIA and signals mocked."""
from contextlib import contextmanager
import ast
import importlib.util
import pathlib
import subprocess
import sys
import types
import unittest
from unittest.mock import Mock

ROOT = pathlib.Path(__file__).resolve().parents[2]
ADAPTER = ROOT / 'shared/scripts/tensor-gpu-systemd-adapter.py'
STANDBY = ROOT / 'hosts/tensor/files/.local/share/tensor-control/visual-standby.py'

spec = importlib.util.spec_from_file_location('gpu_no_eviction_adapter', ADAPTER)
adapter = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = adapter
spec.loader.exec_module(adapter)


class LeaseError(RuntimeError):
    pass


class FakePurge:
    class StandbyEnded(RuntimeError):
        pass

    def __init__(self, failure=False):
        self.failure = failure
        self.reclaim_calls = []
        self.guarded = []

    @contextmanager
    def standby_guard(self, run_dir, epoch=None):
        self.guarded.append(epoch)
        if self.failure:
            raise self.StandbyEnded('no standby')
        yield epoch

    def reclaim(self, *args, **kwargs):
        self.reclaim_calls.append((args, kwargs))
        raise AssertionError('reclaim must never execute on automatic GPU admission')


class FakeProbe:
    def __init__(self, free=8000, wallpaper='active', llama='inactive'):
        self.free = free
        self.wallpaper = wallpaper
        self.llama = llama
        self.calls = []

    def service_state(self, unit, run):
        self.calls.append(('service', unit))
        return self.wallpaper if unit == adapter.WALLPAPER_UNIT else self.llama

    def gpu_memory(self, run):
        self.calls.append(('memory',))
        return {'free_mib': self.free} if self.free != 'unreadable' else None

    def compute_pids(self, run):
        self.calls.append(('compute',))
        return [101, 202]  # Desktop layers may appear as CUDA clients.


class PreserveDesktopTests(unittest.TestCase):
    def make_backend(self, **args):
        probe = FakeProbe(**args)
        purge = FakePurge()
        run = Mock(side_effect=AssertionError('external systemctl/NVIDIA command not allowed'))
        backend = adapter.TensorSchedulerBackend(
            LeaseError, run=run, purge=purge, probe=probe, guard=object())
        return backend, probe, purge, run

    def test_wallpaper_active_and_gpu_job_does_not_kill_anything(self):
        backend, probe, purge, run = self.make_backend()
        backend.prepare('ollama:lfm2.5:8b-a1b-q4_K_M', 123)
        self.assertEqual(purge.guarded, [123])
        self.assertEqual(purge.reclaim_calls, [])
        run.assert_not_called()
        self.assertIn(('service', adapter.WALLPAPER_UNIT), probe.calls)

    def test_large_model_request_does_not_reclaim_hyprland(self):
        backend, probe, purge, run = self.make_backend()
        backend.prepare(backend.LLAMA_RESOURCE, 123)
        self.assertEqual(purge.reclaim_calls, [])
        run.assert_not_called()

    def test_insufficient_memory_defers_without_any_desktop_changes(self):
        backend, probe, purge, run = self.make_backend(free=3000)
        with self.assertRaisesRegex(LeaseError, 'preserve desktop VRAM'):
            backend.prepare('ollama:large', 456)
        self.assertEqual(purge.reclaim_calls, [])
        run.assert_not_called()

    def test_memory_evidence_unknown_denies(self):
        backend, _, purge, run = self.make_backend(free='unreadable')
        with self.assertRaises(LeaseError):
            backend.prepare('embedding', 456)
        self.assertEqual(purge.reclaim_calls, [])
        run.assert_not_called()

    def test_transitional_wallpaper_service_denies_without_stop(self):
        backend, _, purge, run = self.make_backend(wallpaper='deactivating')
        with self.assertRaisesRegex(LeaseError, 'transitioning'):
            backend.prepare('tts', 456)
        self.assertEqual(purge.reclaim_calls, [])
        run.assert_not_called()

    def test_preexisting_llama_is_not_killed(self):
        backend, _, purge, run = self.make_backend(llama='active')
        with self.assertRaisesRegex(LeaseError, 'Unowned llama'):
            backend.prepare('tts', 456)
        self.assertEqual(purge.reclaim_calls, [])
        run.assert_not_called()

    def test_standby_ended_denies_without_changes(self):
        backend, _, purge, run = self.make_backend()
        purge.failure = True
        with self.assertRaisesRegex(LeaseError, 'outside visual standby'):
            backend.prepare('embedding', 456)
        self.assertEqual(purge.reclaim_calls, [])
        run.assert_not_called()


class OptionalOpenLinkHubTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree = ast.parse(STANDBY.read_text())
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                  and n.name == 'hub_profile_if_active')
        code = compile(ast.fix_missing_locations(ast.Module(body=[fn], type_ignores=[])),
                       str(STANDBY), 'exec')
        cls.namespace = {'subprocess': subprocess, 'sys': sys, 'rgb': types.SimpleNamespace()}
        exec(code, cls.namespace)

    def setUp(self):
        self.rgb = Mock()
        self.namespace['rgb'] = self.rgb

    def test_inactive_hub_is_not_started_or_configured(self):
        run = Mock(return_value=types.SimpleNamespace(returncode=3))
        self.namespace['subprocess'] = types.SimpleNamespace(
            run=run, SubprocessError=subprocess.SubprocessError)
        self.assertFalse(self.namespace['hub_profile_if_active']('Off'))
        self.rgb.hub_profile.assert_not_called()
        self.assertEqual(run.call_args.args[0],
                         ['/usr/bin/systemctl', 'is-active', '--quiet', 'openlinkhub.service'])

    def test_active_hub_profile_applied_without_service_restart(self):
        run = Mock(return_value=types.SimpleNamespace(returncode=0))
        self.namespace['subprocess'] = types.SimpleNamespace(
            run=run, SubprocessError=subprocess.SubprocessError)
        self.assertTrue(self.namespace['hub_profile_if_active']('default'))
        self.rgb.hub_profile.assert_called_once_with('default')

    def test_missing_systemd_is_nonfatal_and_does_not_change_fan_state(self):
        run = Mock(side_effect=OSError('systemd unavailable'))
        self.namespace['subprocess'] = types.SimpleNamespace(
            run=run, SubprocessError=subprocess.SubprocessError)
        self.assertFalse(self.namespace['hub_profile_if_active']('Off'))
        self.rgb.hub_profile.assert_not_called()

    def test_source_uses_optional_hub_on_enter_and_resume(self):
        source = STANDBY.read_text()
        self.assertIn("hub_profile_if_active('Off')", source)
        self.assertIn("hub_profile_if_active('default')", source)
        self.assertNotIn("rgb.hub_profile('Off')", source)
        self.assertNotIn("rgb.hub_profile('default')", source)


if __name__ == '__main__':
    unittest.main()
