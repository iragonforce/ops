"""Non-destructive tests for Tensor's standby GPU application inventory."""
from __future__ import annotations

import fcntl
import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import Mock, patch

SOURCE = (Path(__file__).resolve().parents[2]
          / 'hosts/tensor/files/.local/share/tensor-control/gpu-app-checkpoint.py')
SPEC = importlib.util.spec_from_file_location('gpu_app_checkpoint', SOURCE)
checkpoint = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checkpoint)
BOOT_ID = '00000000-1111-2222-3333-444444444444'


def proc(pid, ppid, name, *, cgroup='0::/user.slice/user-1000.slice/session-2.scope',
         exe=None):
    return {'pid': pid, 'ppid': ppid, 'pgid': pid, 'comm': name,
            'start_ticks': pid + 1234567, 'exe': exe or '/usr/bin/' + name,
            'cgroup': cgroup}


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        bitwarden = ('0::/user.slice/user-1000.slice/user@1000.service/'
                     'app.slice/app-flatpak-com.bitwarden.desktop-1428908318.scope')
        wallpaper = ('0::/user.slice/user-1000.slice/user@1000.service/'
                     'app.slice/wallpaper-engine-sync.service')
        self.procs = {p['pid']: p for p in [
            proc(1180, 1143, 'Hyprland'),
            proc(1307, 1180, 'Xwayland'),
            proc(3652, 1180, 'ChatGPT', exe='/usr/lib/chatgpt/ChatGPT'),
            proc(3903, 3652, 'ChatGPT', exe='/usr/lib/chatgpt/ChatGPT'),
            proc(3517, 3652, 'ChatGPT', exe='/usr/lib/chatgpt/ChatGPT'),
            proc(5016, 1180, 'bash'),
            proc(5345, 5016, 'steam'),
            proc(6423, 5345, 'steamwebhelper'),
            proc(161299, 161219, 'bitwarden-app', cgroup=bitwarden),
            proc(315925, 1280, 'linux-wallpaper', cgroup=wallpaper),
        ]}
        self.gpu = [{'pid': 1180, 'types': ['G']},
                    {'pid': 1307, 'types': ['G']},
                    {'pid': 3903, 'types': ['G']},
                    {'pid': 5345, 'types': ['G']},
                    {'pid': 6423, 'types': ['G']},
                    {'pid': 161299, 'types': ['G']},
                    {'pid': 315925, 'types': ['C+G']}]
        self.windows = [{'pid': 3517, 'address': '0xbeef', 'class': 'Chatgpt',
                         'title': 'ChatGPT', 'workspace': {'id': 2, 'name': '2'},
                         'monitor': 0, 'mapped': True},
                        {'pid': 5345, 'address': '0xcafe', 'class': 'steam',
                         'title': 'Steam', 'workspace': {'id': 4, 'name': '4'},
                         'monitor': 0}]
        self.monitors = [{'id': 0, 'name': 'DP-5'}, {'id': 1, 'name': 'DP-3'}]

    def build(self):
        return checkpoint.build_snapshot(epoch=1234, boot_id=BOOT_ID,
                                         gpu=self.gpu, windows=self.windows,
                                         monitors=self.monitors,
                                         processes=self.procs, now_ns=5000)

    def test_window_geometry_supports_negative_monitor_coordinates(self):
        self.windows[0].update(at=[-1292, 4], size=[1288, 2296])
        self.windows[1].update(at=[1722, 61], size=[1714, 1375])
        result = self.build()
        self.assertEqual(result['windows'][0]['at'], [-1292, 4])
        self.assertEqual(result['windows'][0]['size'], [1288, 2296])
        self.assertEqual(result['windows'][1]['at'], [1722, 61])
        self.assertEqual(result['windows'][1]['size'], [1714, 1375])

    def test_helper_and_window_share_parent_application(self):
        result = self.build()
        chat_gpu = next(p for p in result['gpu_clients'] if p['pid'] == 3903)
        chat_window = next(w for w in result['windows'] if w['pid'] == 3517)
        self.assertEqual(chat_gpu['group_id'], chat_window['group_id'])
        root = next(g for g in result['applications'] if g['id'] == chat_gpu['group_id'])
        self.assertEqual(root['root_pid'], 3652)
        self.assertEqual(root['gpu_pids'], [3903])
        self.assertEqual(root['windows'], ['0xbeef'])
        self.assertEqual(chat_window['monitor_name'], 'DP-5')
        self.assertEqual(chat_window['workspace_name'], '2')
        self.assertEqual(chat_window['start_ticks'], self.procs[3517]['start_ticks'])

    def test_steam_helpers_share_steam_parent_not_login_shell(self):
        result = self.build()
        mapping = {entry['pid']: entry['group_id'] for entry in result['gpu_clients']}
        self.assertEqual(mapping[5345], mapping[6423])
        self.assertTrue(mapping[5345].startswith('process:5345:'))
        self.assertNotIn(5016, [group['root_pid'] for group in result['applications']])

    def test_flatpak_and_wallpaper_are_grouped_by_supervisor(self):
        mapping = {entry['pid']: entry['group_id'] for entry in self.build()['gpu_clients']}
        self.assertIn('app-flatpak-com.bitwarden.desktop', mapping[161299])
        self.assertEqual(mapping[315925], 'unit:wallpaper-engine-sync.service')

    def test_compositor_protected_and_no_sensitive_argv(self):
        result = self.build()
        roots = {p['root_pid']: p for p in result['applications']}
        self.assertTrue(roots[1180]['protected'])
        self.assertTrue(roots[1307]['protected'])
        self.assertTrue(all('argv' not in proc and 'environ' not in proc
                            for proc in result['processes']))
        self.assertEqual(result['purpose'], 'inventory-only')
        self.assertEqual(result['boot_id'], BOOT_ID)

    def test_missing_pid_recorded_without_inventing_process_identity(self):
        self.gpu.append({'pid': 999999, 'types': ['C']})
        result = self.build()
        self.assertEqual(result['missing_processes'], [999999])
        unknown = next(item for item in result['gpu_clients'] if item['pid'] == 999999)
        self.assertIsNone(unknown['start_ticks'])
        self.assertIsNone(unknown['group_id'])

    def test_bad_boot_id_rejected(self):
        with self.assertRaises(checkpoint.CheckpointError):
            checkpoint.build_snapshot(epoch=1234, boot_id='../bad', gpu=[],
                                      windows=[], monitors=[], processes={})

    def test_proc_stat_handles_parentheses_in_command(self):
        fields = ['S', '123', '456'] + ['0'] * 16 + ['789']
        self.assertEqual(checkpoint._proc_stat('42 (odd ) program) ' + ' '.join(fields)),
                         (123, 456, 789))


class GuardAndStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run_dir = Path(self.temp.name)
        self.lock = self.run_dir / checkpoint.LOCK
        self.lock.touch(mode=0o600)
        self.marker = self.run_dir / checkpoint.MARKER
        self.marker.write_text('standby\n')
        self.marker.chmod(0o600)
        self.epoch = self.marker.stat().st_mtime_ns

    def test_wake_and_stale_epoch_refused(self):
        self.marker.write_text('recovering\n')
        with self.assertRaises(checkpoint.CheckpointError):
            with checkpoint.standby_guard(self.run_dir, self.marker.stat().st_mtime_ns):
                self.fail('Not standby')
        self.marker.write_text('standby\n')
        with self.assertRaises(checkpoint.CheckpointError):
            with checkpoint.standby_guard(self.run_dir, self.epoch - 1):
                self.fail('Old epoch')

    def test_concurrent_resume_lock_refuses_snapshot(self):
        with self.lock.open('rb') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            with self.assertRaises(checkpoint.CheckpointError):
                with checkpoint.standby_guard(self.run_dir, self.epoch):
                    self.fail('Should not acquire during resume')

    def test_capture_is_atomic_private_and_idempotent(self):
        with patch.object(checkpoint, 'gpu_snapshot', return_value=[{'pid': 99, 'types': ['G']}]) as gpu, \
             patch.object(checkpoint, 'hypr_snapshot', return_value=([], [])) as hypr, \
             patch.object(checkpoint, 'process_snapshot', return_value={}) as proc:
            first = checkpoint.capture(run_dir=self.run_dir, epoch=self.epoch)
            second = checkpoint.capture(run_dir=self.run_dir, epoch=self.epoch)
        self.assertEqual(first, second)
        self.assertEqual(gpu.call_count, 1)
        self.assertEqual(hypr.call_count, 1)
        self.assertEqual(proc.call_count, 1)
        self.assertEqual(stat.S_IMODE(first.parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(first.stat().st_mode), 0o600)
        data = json.loads(first.read_text())
        self.assertEqual(data['standby_epoch_ns'], self.epoch)
        self.assertEqual(data['purpose'], 'inventory-only')
        self.assertEqual(data['missing_processes'], [99])
        self.assertFalse(list(first.parent.glob('.checkpoint-*')))

    def test_corrupt_previous_checkpoint_never_overwritten(self):
        with patch.object(checkpoint, 'gpu_snapshot', return_value=[]), \
             patch.object(checkpoint, 'hypr_snapshot', return_value=([], [])), \
             patch.object(checkpoint, 'process_snapshot', return_value={}):
            target = checkpoint.capture(run_dir=self.run_dir, epoch=self.epoch)
        target.write_text('corrupt')
        with self.assertRaisesRegex(checkpoint.CheckpointError, 'corrupt'):
            checkpoint.capture(run_dir=self.run_dir, epoch=self.epoch)
        self.assertEqual(target.read_text(), 'corrupt')

    def test_no_capture_when_awake_and_no_gpu_probe(self):
        self.marker.unlink()
        with patch.object(checkpoint, 'gpu_snapshot') as gpu:
            with self.assertRaises(checkpoint.CheckpointError):
                checkpoint.capture(run_dir=self.run_dir, epoch=self.epoch)
        gpu.assert_not_called()

    def test_symlink_checkpoint_directory_refused(self):
        target = self.run_dir / 'target'
        target.mkdir()
        (self.run_dir / checkpoint.CHECKPOINT_DIR).symlink_to(target)
        with self.assertRaisesRegex(checkpoint.CheckpointError, 'symlink'):
            checkpoint._checkpoint_directory(self.run_dir)


class ExternalObservationTests(unittest.TestCase):
    def test_nvidia_report_parses_gpu_pids_without_shell(self):
        report = ("# gpu         pid   type   sm mem\n"
                  "    0        1180     G    4  2\n"
                  "    0        3903   C+G    -  -\n"
                  "    0           -     -    -  -\n"
                  "    0        3903     G    -  -\n")
        with patch.object(checkpoint.subprocess, 'run', return_value=Mock(stdout=report)) as run:
            result = checkpoint.gpu_snapshot()
        self.assertEqual(result, [{'pid': 1180, 'types': ['G']},
                                  {'pid': 3903, 'types': ['C+G', 'G']}])
        self.assertEqual(run.call_args.args[0], ['/usr/bin/nvidia-smi', 'pmon', '-c', '1'])

    def test_hypr_discovery_uses_live_session_signature(self):
        observations = [[{'time': 10, 'instance': 'older', 'wl_socket': 'wayland-0'},
                         {'time': 20, 'instance': 'newer', 'wl_socket': 'wayland-1'}],
                        [{'pid': 3517, 'class': 'Chatgpt'}],
                        [{'id': 0, 'name': 'DP-5'}]]
        with patch.object(checkpoint, '_json_command', side_effect=observations) as command:
            windows, monitors = checkpoint.hypr_snapshot(Path('/run/user/1000'))
        self.assertEqual(windows[0]['pid'], 3517)
        self.assertEqual(monitors[0]['name'], 'DP-5')
        self.assertEqual(command.call_args_list[1].kwargs['env']['HYPRLAND_INSTANCE_SIGNATURE'], 'newer')
        self.assertEqual(command.call_args_list[1].kwargs['env']['WAYLAND_DISPLAY'], 'wayland-1')

    def test_refuse_when_hyprland_unavailable(self):
        with patch.object(checkpoint, '_json_command', return_value=[]):
            with self.assertRaises(checkpoint.CheckpointError):
                checkpoint.hypr_snapshot(Path('/run/user/1000'))


if __name__ == '__main__':
    unittest.main()
