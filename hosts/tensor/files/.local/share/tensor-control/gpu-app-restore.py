#!/usr/bin/env python3
"""Read-only restoration eligibility for GPU-reclaimed desktop applications.

This source-only stage *never* runs a saved command line, launches a process,
restarts a service, or changes a display. It builds a conservative restoration
plan from the verified, private checkpoint and its termination journal.

Usage: gpu-app-restore.py --plan --standby-epoch EPOCH
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

# The reclaimer's exact snapshot and journal schemas are deliberately reused.
RUN_DIR = Path(f'/run/user/{os.getuid()}')
DIRECTORY = 'gpu-app-checkpoints'
CHECKPOINT_SCHEMA = 1
JOURNAL_SCHEMA = 1
BOOT_ID_RE = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z')
MAX_EVIDENCE_SIZE = 4 * 1024 * 1024

# These are internal identifiers for vetted future launchers, NEVER commands
# extracted from a process argv, window title, or checkpoint file.
# Match executable *and* window class so a helper cannot impersonate its owner.
LAUNCH_POLICY = {
    ('ghostty', '/usr/bin/ghostty', 'com.mitchellh.ghostty'): 'ghostty',
    ('zen-bin', '/opt/zen-browser-bin/zen-bin', 'zen'): 'zen-browser',
    ('Telegram', '/usr/bin/Telegram', 'TelegramDesktop'): 'telegram',
}
PROTECTED_NAMES = frozenset({
    'Hyprland', 'Xwayland', 'Xorg', 'uwsm', 'systemd', 'agetty',
    'hypridle', 'hyprlock', 'swayosd-server', 'swaync',
    'linux-wallpaperengine', 'linux-wallpaper',
    'steamwebhelper', 'explorer.exe',
})


class RestoreError(RuntimeError):
    """Do not derive launch permission from untrusted or ambiguous evidence."""


def _directory(run_dir: Path) -> Path:
    base = Path(run_dir) / DIRECTORY
    try:
        info = base.lstat()
    except OSError as exc:
        raise RestoreError('Checkpoint directory unavailable') from exc
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise RestoreError('Untrusted checkpoint directory')
    return base


def _read_private_json(path: Path) -> dict:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except OSError as exc:
        raise RestoreError('Required evidence file unavailable') from exc
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
                or info.st_size > MAX_EVIDENCE_SIZE):
            raise RestoreError('Untrusted evidence file')
        with os.fdopen(fd, encoding='utf-8') as stream:
            fd = -1
            value = json.load(stream)
    except (ValueError, UnicodeError) as exc:
        raise RestoreError('Malformed evidence JSON') from exc
    finally:
        if fd >= 0:
            os.close(fd)
    if not isinstance(value, dict):
        raise RestoreError('Evidence must be an object')
    return value


def _positive_int(value) -> bool:
    return type(value) is int and value > 0


def read_evidence(*, run_dir: Path = RUN_DIR, epoch: int, boot_id: str | None = None):
    """Read a single boot+epoch pair without creating or modifying any files."""
    if not _positive_int(epoch):
        raise RestoreError('Invalid standby epoch')
    current_boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    if not BOOT_ID_RE.fullmatch(current_boot) or (boot_id is not None and boot_id != current_boot):
        raise RestoreError('Checkpoint does not match this boot')
    base = _directory(run_dir)
    snapshot = _read_private_json(base / f'{current_boot}-{epoch}.json')
    journal = _read_private_json(base / f'{current_boot}-{epoch}.reclamation.json')
    common = {'uid': os.geteuid(), 'boot_id': current_boot, 'standby_epoch_ns': epoch}
    for obj in (snapshot, journal):
        if any(obj.get(name) != value for name, value in common.items()):
            raise RestoreError('Checkpoint and journal identities conflict')
    if (snapshot.get('schema') != CHECKPOINT_SCHEMA
            or snapshot.get('purpose') != 'inventory-only'
            or journal.get('schema') != JOURNAL_SCHEMA
            or journal.get('purpose') != 'reclamation-evidence-only'):
        raise RestoreError('Unexpected evidence schema')
    if (not isinstance(snapshot.get('gpu_clients'), list)
            or not isinstance(snapshot.get('applications'), list)
            or not isinstance(snapshot.get('windows'), list)
            or not isinstance(journal.get('entries'), dict)
            or len(snapshot['gpu_clients']) > 2048
            or len(snapshot['applications']) > 2048
            or len(snapshot['windows']) > 4096
            or len(journal['entries']) > 1024):
        raise RestoreError('Invalid evidence collections')
    clients = {}
    for client in snapshot['gpu_clients']:
        if not isinstance(client, dict):
            raise RestoreError('Malformed GPU client evidence')
        pid, start, gid = client.get('pid'), client.get('start_ticks'), client.get('group_id')
        if (not _positive_int(pid) or pid in clients or
                (start is not None and not _positive_int(start)) or
                (gid is not None and not isinstance(gid, str))):
            raise RestoreError('Conflicting GPU process identity')
        clients[pid] = (start, gid)
    groups = {}
    for group in snapshot['applications']:
        if not isinstance(group, dict) or not isinstance(group.get('id'), str):
            raise RestoreError('Malformed application group')
        gid = group['id']
        if (not gid or len(gid) > 256 or gid in groups or not _positive_int(group.get('root_pid'))
                or not _positive_int(group.get('root_start_ticks'))
                or not isinstance(group.get('windows'), list)
                or not isinstance(group.get('gpu_pids'), list)):
            raise RestoreError('Ambiguous application group')
        groups[gid] = group
    for pid, (_, gid) in clients.items():
        if gid is not None and gid not in groups:
            raise RestoreError('GPU client references missing application group')
    for key, entry in journal['entries'].items():
        if (not isinstance(key, str) or not key.isdecimal()
                or int(key) not in clients or not isinstance(entry, dict)
                or clients[int(key)][0] is None
                or entry.get('start_ticks') != clients[int(key)][0]
                or not isinstance(entry.get('attempts'), list)
                or len(entry['attempts']) > 16):
            raise RestoreError('Unverified reclamation identity')
        delivered = False
        for attempt in entry['attempts']:
            if (not isinstance(attempt, dict)
                    or attempt.get('signal') not in ('SIGTERM', 'SIGKILL')
                    or attempt.get('status') not in ('intent', 'sent', 'not-delivered')
                    or not _positive_int(attempt.get('intent_at_ns'))
                    or (attempt.get('status') == 'sent') !=
                    (attempt.get('sent_at_ns') is not None)
                    or (attempt.get('sent_at_ns') is not None
                        and not _positive_int(attempt['sent_at_ns']))):
                raise RestoreError('Malformed signal evidence')
            delivered |= attempt['status'] == 'sent'
        exited_at = entry.get('exit_observed_at_ns')
        if exited_at is not None and (not _positive_int(exited_at) or not delivered):
            raise RestoreError('Process exit has no verified signal delivery')
    return snapshot, journal


def original_identity_status(pid: int, start_ticks: int, proc_root: Path = Path('/proc')) -> str:
    """Do not confuse an unreadable process with a confirmed exit."""
    try:
        raw = (proc_root / str(pid) / 'stat').read_text()
    except FileNotFoundError:
        return 'exited'
    except OSError:
        return 'unknown'
    try:
        boundary = raw.rfind(') ')
        if boundary < 0:
            return 'unknown'
        fields = raw[boundary + 2:].split()
        if len(fields) <= 19:
            return 'unknown'
        if fields[0] in ('Z', 'X') or int(fields[19]) != start_ticks:
            return 'exited'
        return 'live'
    except (ValueError, IndexError):
        return 'unknown'


def _launcher(group: dict, snapshot: dict) -> str | None:
    if (group.get('protected') is not False or group.get('unit') is not None
            or group.get('root_comm') in PROTECTED_NAMES):
        return None
    classes = {w.get('class') for w in snapshot['windows']
               if isinstance(w, dict) and w.get('group_id') == group['id']}
    for (comm, exe, klass), launcher in LAUNCH_POLICY.items():
        if group.get('root_comm') == comm and group.get('root_exe') == exe and klass in classes:
            return launcher
    return None


def plan_restore(snapshot: dict, journal: dict, *, identity_status, current_windows: list,
                 lease_ready: bool, desktop_awake: bool) -> list[dict]:
    """Pure, conservative planning. Never exposes executable argv from evidence."""
    if not isinstance(current_windows, list):
        raise RestoreError('Current Hyprland windows not verified')
    clients = {item['pid']: item for item in snapshot['gpu_clients']}
    stopped_groups = set()
    for key, entry in journal['entries'].items():
        if entry['exit_observed_at_ns'] is not None:
            gid = clients[int(key)].get('group_id')
            if gid is not None:
                stopped_groups.add(gid)
    result = []
    for group in sorted(snapshot['applications'], key=lambda item: item['id']):
        if group['id'] not in stopped_groups:
            continue
        root_pid, root_ticks = group['root_pid'], group['root_start_ticks']
        # The original root must itself have been terminated by our reclaim.
        # A killed Electron/Steam helper is not enough to restart the parent.
        root_record = journal['entries'].get(str(root_pid))
        if (not root_record or root_record.get('start_ticks') != root_ticks
                or root_record.get('exit_observed_at_ns') is None):
            reason = 'helper_only'
        elif identity_status(root_pid, root_ticks) != 'exited':
            reason = 'root_alive_or_unverified'
        else:
            launcher = _launcher(group, snapshot)
            if launcher is None:
                reason = 'unsupported_or_supervised'
            else:
                classes = {w.get('class') for w in snapshot['windows']
                           if isinstance(w, dict) and w.get('group_id') == group['id']
                           and isinstance(w.get('class'), str)}
                if any(isinstance(w, dict) and w.get('class') in classes for w in current_windows):
                    reason = 'already_running'
                elif not desktop_awake:
                    reason = 'desktop_not_awake'
                elif not lease_ready:
                    reason = 'managed_gpu_busy'
                else:
                    reason = 'eligible'
        result.append({'group_id': group['id'], 'launcher': _launcher(group, snapshot),
                       'action': 'candidate' if reason == 'eligible' else 'skip_or_defer',
                       'reason': reason})
    return result


def plan_current(*, run_dir: Path = RUN_DIR, epoch: int) -> list[dict]:
    """Read-only CLI with fail-closed lease and session checks."""
    snapshot, journal = read_evidence(run_dir=run_dir, epoch=epoch)
    marker = Path(run_dir) / 'tensor-visual-standby.json'
    desktop_awake = not marker.exists() and not marker.is_symlink()
    lease_ready = False
    # An unverified or missing lease DB is never permission to restore.
    try:
        import importlib.util
        path = Path(__file__).resolve().parent.parent / 'tensor-gpu/tensor-gpu-lifecycle-guard.py'
        spec = importlib.util.spec_from_file_location('gpu_restore_lease_guard', path)
        if spec is None or spec.loader is None:
            raise RestoreError('GPU lease guard unavailable')
        guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
        state = guard.read_state(Path.home() / '.local/state/tensor-gpu-lease/queue.sqlite3')
        lease_ready = (state.get('mode') == 'normal' and state.get('leases') == 0
                       and state.get('resource') is None and state.get('restore_wallpaper') is False)
    except (OSError, RuntimeError, ValueError, ImportError):
        pass
    env = os.environ.copy()
    env['XDG_RUNTIME_DIR'] = str(run_dir)
    try:
        instances_output = subprocess.run(['hyprctl', '-j', 'instances'], env=env,
                                          check=True, capture_output=True, text=True, timeout=5)
        instances = json.loads(instances_output.stdout)
        if not isinstance(instances, list) or not instances:
            raise ValueError('No live compositor')
        instance = max(instances, key=lambda item: item['time'])
        env['HYPRLAND_INSTANCE_SIGNATURE'] = instance['instance']
        env['WAYLAND_DISPLAY'] = instance['wl_socket']
        output = subprocess.run(['hyprctl', '-j', 'clients'], env=env, check=True,
                                capture_output=True, text=True, timeout=5)
        windows = json.loads(output.stdout)
        if not isinstance(windows, list):
            raise ValueError('Hyprland returned non-list windows')
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        raise RestoreError('Cannot verify current desktop windows') from exc
    return plan_restore(snapshot, journal, identity_status=original_identity_status,
                        current_windows=windows, lease_ready=lease_ready,
                        desktop_awake=desktop_awake)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', action='store_true', required=True,
                        help='read-only verification; no applications are launched')
    parser.add_argument('--standby-epoch', type=int, required=True)
    args = parser.parse_args(argv)
    try:
        result = plan_current(epoch=args.standby_epoch)
    except (RestoreError, OSError) as exc:
        print(f'GPU restore planning refused: {exc}', file=sys.stderr)
        return 1
    print(json.dumps({'mode': 'read-only', 'automatic_restore_enabled': False,
                      'candidates': result}, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
