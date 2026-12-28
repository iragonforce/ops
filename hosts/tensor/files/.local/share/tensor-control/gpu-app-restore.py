#!/usr/bin/env python3
"""Guarded restoration for GPU-reclaimed desktop applications.

Only built-in, fixed commands are launched from validated journal evidence;
process arguments, window titles and checkpoint data are never executed.

Usage: gpu-app-restore.py (--plan | --run | --startup-admit) [--standby-epoch EPOCH]
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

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


class SupersededRestore(RestoreError):
    """A later wake superseded this worker; stop it without a retry."""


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
    lease_ready = _lease_available()
    _, windows = _desktop_context(run_dir)
    return plan_restore(snapshot, journal, identity_status=original_identity_status,
                        current_windows=windows, lease_ready=lease_ready,
                        desktop_awake=desktop_awake)


# Stage 5: the only executable actions are this fixed, audited launch policy.
# Saved argv, window titles, and cgroup strings are never executable input.
LAUNCH_COMMANDS = {
    'dolphin': ('/home/iragonforce/.local/bin/dolphin',),
    'obsidian': ('/home/iragonforce/.local/bin/obsidian-gpu',),
    'ghostty': ('/usr/bin/ghostty',),
    'btop-term': ('/usr/bin/ghostty', '--class=com.btop.term', '-e', 'btop'),
    'zen-browser': ('/usr/bin/zen-browser',),
    'telegram': ('/usr/bin/Telegram',),
    'openrgb-client': ('/usr/bin/openrgb', '--gui', '--client', '127.0.0.1:6742'),
    'bitwarden': ('/usr/bin/flatpak', 'run', 'com.bitwarden.desktop'),
    'proton-mail': ('/usr/bin/snap', 'run', 'proton-mail'),
    'chatgpt': ('/usr/bin/chatgpt',),
    'hermes': ('/home/iragonforce/.local/bin/hermes', 'desktop'),
    'steam': ('/usr/bin/steam',),
    'swaync-service': ('/usr/bin/systemctl', '--user', 'start', 'swaync.service'),
}
REQUEST_SCHEMA = 1
DISPATCH_SCHEMA = 1
RESTORE_LOCK = 'restore-dispatch.lock'


def _atomic_json(path: Path, value: dict) -> None:
    """Private atomic replacement; refuse existing links or public files."""
    base = _directory(path.parent.parent)
    if path.parent != base:
        raise RestoreError('State path escapes checkpoint directory')
    if path.exists() or path.is_symlink():
        _read_private_json(path)
    fd, temporary = tempfile.mkstemp(prefix='.restore-', dir=base)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            fd = -1
            json.dump(value, stream, sort_keys=True, separators=(',', ':'))
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        dirfd = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        if fd >= 0:
            os.close(fd)
        Path(temporary).unlink(missing_ok=True)


def _request_path(run_dir: Path) -> Path:
    return _directory(run_dir) / 'restore-request.json'


def request_restore(epoch: int, *, run_dir: Path = RUN_DIR, run=subprocess.run) -> bool:
    """Called after successful display wake, outside the standby lock.

    A missing inventory/journal means nothing was reclaimed: do not start a
    worker. A malformed present record is an error, never silent approval.
    """
    if not _positive_int(epoch):
        raise RestoreError('Invalid wake epoch')
    base = Path(run_dir) / DIRECTORY
    if not base.exists() and not base.is_symlink():
        return False
    _directory(run_dir)
    boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    inventory = base / f'{boot_id}-{epoch}.json'
    journal = base / f'{boot_id}-{epoch}.reclamation.json'
    marker = Path(run_dir) / 'tensor-visual-standby.json'
    if marker.exists() or marker.is_symlink():
        raise RestoreError('Cannot request applications while desktop is asleep')
    if inventory.exists() or journal.exists():
        read_evidence(run_dir=run_dir, epoch=epoch)
    # Replace the request even when there is no new inventory. This cancels
    # retries from an older wake after the user has entered standby again.
    request = {'schema': REQUEST_SCHEMA, 'uid': os.geteuid(),
               'boot_id': boot_id, 'standby_epoch_ns': epoch}
    _atomic_json(_request_path(run_dir), request)
    if not inventory.exists() and not journal.exists():
        return False
    argv = ['/usr/bin/systemd-run', '--user', '--no-block', '--collect',
            f'--unit=gpu-app-restore-{epoch}', '--property=Restart=on-failure',
            '--property=RestartSec=10s', '--', '/usr/bin/python3', '-B',
            str(Path(__file__).resolve()), '--run', '--standby-epoch', str(epoch)]
    cp = run(argv, check=True, capture_output=True, text=True, timeout=8)
    return cp.returncode == 0


def _validate_request(run_dir: Path, epoch: int) -> None:
    state = _read_private_json(_request_path(run_dir))
    boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    if (state.get('schema') != REQUEST_SCHEMA or state.get('uid') != os.geteuid()
            or state.get('boot_id') != boot_id or type(state.get('standby_epoch_ns')) is not int):
        raise RestoreError('Malformed restore request')
    if state['standby_epoch_ns'] != epoch:
        raise SupersededRestore('A newer wake superseded this restore worker')


def _dispatch_path(run_dir: Path, epoch: int) -> Path:
    boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    return _directory(run_dir) / f'{boot_id}-{epoch}.dispatch.json'


@contextmanager
def _dispatch_guard(run_dir: Path):
    """Single-consumer dispatch, without trusting unowned lock files."""
    path = _directory(run_dir) / RESTORE_LOCK
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        meta = os.fstat(fd)
        if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.geteuid()
                or stat.S_IMODE(meta.st_mode) != 0o600 or meta.st_nlink != 1):
            raise RestoreError('Invalid restore lock')
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


@contextmanager
def _awake_guard(run_dir: Path, *, ready_epoch=None):
    """Do not race a new standby transition while enqueueing a launcher."""
    path = Path(run_dir) / 'tensor-visual-standby.lock'
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid()
                or stat.S_IMODE(st.st_mode) & 0o077):
            raise RestoreError('Untrusted standby lock')
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RestoreError('Standby transition is in progress') from exc
        marker = Path(run_dir) / 'tensor-visual-standby.json'
        if marker.exists() or marker.is_symlink():
            # Only the current session/layout workers can overlap lighting.
            # Legacy, startup and other callers still require marker removal.
            if (not _positive_int(ready_epoch) or marker.is_symlink()
                    or marker.read_text().strip() != 'recovering'):
                raise RestoreError('Desktop is in standby or recovery')
            ready = _read_private_json(Path(run_dir) / 'tensor-visual-standby-recovery.json')
            if (ready.get('version') != 1 or ready.get('uid') != os.geteuid()
                    or ready.get('boot_id') != Path('/proc/sys/kernel/random/boot_id').read_text().strip()
                    or ready.get('epoch_ns') != ready_epoch
                    or ready.get('desktop_ready_ns') != marker.stat().st_mtime_ns):
                raise RestoreError('Desktop recovery has not reached this epoch')
        yield
    finally:
        os.close(fd)


def _desktop_context(run_dir: Path) -> tuple[dict, list[dict]]:
    env = os.environ.copy()
    env['XDG_RUNTIME_DIR'] = str(run_dir)
    try:
        instances = subprocess.run(['hyprctl', '-j', 'instances'], env=env,
                                   check=True, capture_output=True, text=True, timeout=5)
        choices = json.loads(instances.stdout)
        if not isinstance(choices, list) or not choices:
            raise ValueError('No active Hyprland instance')
        instance = max(choices, key=lambda item: item['time'])
        signature, display = instance['instance'], instance['wl_socket']
        if (not isinstance(signature, str) or not isinstance(display, str)
                or not signature or not display or len(signature) > 256 or len(display) > 256
                or any(x in signature + display for x in ('\x00', '\r', '\n'))):
            raise ValueError('Invalid Hyprland session')
        env['HYPRLAND_INSTANCE_SIGNATURE'] = signature
        env['WAYLAND_DISPLAY'] = display
        env['DISPLAY'] = ':0'
        env['XDG_CURRENT_DESKTOP'] = 'Hyprland'
        clients = subprocess.run(['hyprctl', '-j', 'clients'], env=env,
                                 check=True, capture_output=True, text=True, timeout=5)
        windows = json.loads(clients.stdout)
        if not isinstance(windows, list):
            raise ValueError('Unverified Hyprland windows')
        return env, windows
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        raise RestoreError('Cannot verify current desktop session') from exc


def _lease_available() -> bool:
    import importlib.util
    guard_path = Path(__file__).resolve().parent.parent / 'tensor-gpu' / 'tensor-gpu-lifecycle-guard.py'
    try:
        spec = importlib.util.spec_from_file_location('gpu_restore_guard_runtime', guard_path)
        if spec is None or spec.loader is None:
            return False
        guard = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = guard
        spec.loader.exec_module(guard)
        state = guard.read_state(Path.home() / '.local/state/tensor-gpu-lease/queue.sqlite3')
        return (state.get('mode') == 'normal' and state.get('leases') == 0
                and state.get('resource') is None and state.get('restore_wallpaper') is False)
    except (OSError, RuntimeError, ValueError, ImportError):
        return False


def _restore_status(run_dir: Path, epoch: int) -> tuple[Path, dict]:
    path = _dispatch_path(run_dir, epoch)
    expected = {'schema': DISPATCH_SCHEMA, 'uid': os.geteuid(),
                'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
                'standby_epoch_ns': epoch}
    if path.exists() or path.is_symlink():
        record = _read_private_json(path)
        if any(record.get(k) != v for k, v in expected.items()):
            raise RestoreError('Conflicting restore dispatch state')
    else:
        record = {**expected, 'attempted': []}
    if (not isinstance(record.get('attempted'), list)
            or any(not isinstance(g, str) or len(g) > 256 for g in record['attempted'])
            or len(set(record['attempted'])) != len(record['attempted'])):
        raise RestoreError('Corrupt restore dispatch attempts')
    return path, record


def _launch_command(launcher: str, group_id: str, epoch: int, env: dict) -> list[str]:
    command = LAUNCH_COMMANDS.get(launcher)
    if command is None:
        raise RestoreError('Unknown application launcher')
    for key in ('WAYLAND_DISPLAY', 'HYPRLAND_INSTANCE_SIGNATURE', 'XDG_RUNTIME_DIR',
                'DISPLAY', 'XDG_CURRENT_DESKTOP'):
        value = env.get(key, '')
        if not isinstance(value, str) or not value or any(ch in value for ch in '\x00\r\n'):
            raise RestoreError('Unverified desktop launch environment')
    digest = hashlib.sha256(group_id.encode('utf-8')).hexdigest()[:16]
    return ['/usr/bin/systemd-run', '--user', '--no-block', '--collect',
            f'--unit=gpu-app-launch-{epoch}-{digest}',
            *[f'--setenv={key}={env[key]}' for key in
              ('WAYLAND_DISPLAY', 'HYPRLAND_INSTANCE_SIGNATURE', 'XDG_RUNTIME_DIR',
               'DISPLAY', 'XDG_CURRENT_DESKTOP')], '--', *command]


def run_restore_once(*, epoch: int, run_dir: Path = RUN_DIR, run=subprocess.run,
                     lease_available=None, desktop_context=None,
                     identity_status=original_identity_status) -> str:
    """Attempt verified, one-shot launch dispatch. Return done/deferred.

    A reservation is written before each systemd-run call: ambiguity after a
    crash or systemd transport error is safer than launching duplicates.
    """
    if lease_available is None:
        lease_available = _lease_available
    if desktop_context is None:
        desktop_context = _desktop_context
    with _dispatch_guard(run_dir), _awake_guard(run_dir):
        _validate_request(run_dir, epoch)
        snapshot, journal = read_evidence(run_dir=run_dir, epoch=epoch)
        available = lease_available()
        if not available:
            return 'deferred'
        env, windows = desktop_context(run_dir)
        plans = plan_restore(snapshot, journal, identity_status=identity_status,
                             current_windows=windows, lease_ready=True, desktop_awake=True)
        path, status = _restore_status(run_dir, epoch)
        pending = [p for p in plans if p['action'] == 'candidate'
                   and p['group_id'] not in status['attempted']]
        for plan in pending:
            # Window state may change after the earlier plan. Re-evaluate just
            # before every dispatch while still holding the awake lock.
            env, windows = desktop_context(run_dir)
            current = plan_restore(snapshot, journal, identity_status=identity_status,
                                   current_windows=windows, lease_ready=lease_available(),
                                   desktop_awake=True)
            matching = next((p for p in current if p['group_id'] == plan['group_id']), None)
            if matching is None or matching['action'] != 'candidate':
                if matching is not None and matching['reason'] == 'managed_gpu_busy':
                    return 'deferred'
                continue
            gid = matching['group_id']
            status['attempted'].append(gid)
            _atomic_json(path, status)
            try:
                command = _launch_command(matching['launcher'], gid, epoch, env)
                run(command, check=True, capture_output=True, text=True, timeout=8)
            except (OSError, subprocess.SubprocessError, RestoreError) as exc:
                # An ambiguous transport failure never retries automatically.
                print(f'GPU app launch not verified: {matching["launcher"]}: {type(exc).__name__}',
                      file=sys.stderr)
        return 'done'


def _run_cli(epoch: int) -> int:
    try:
        result = run_restore_once(epoch=epoch)
    except SupersededRestore:
        return 0
    except (RestoreError, OSError) as exc:
        print(f'GPU application restoration refused: {exc}', file=sys.stderr)
        return 75
    if result == 'deferred':
        return 75   # systemd transient unit retries on failure, after 10 seconds.
    return 0

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--plan', action='store_true', help='read-only restoration eligibility')
    mode.add_argument('--run', action='store_true', help='guarded, allowlisted application relaunch')
    mode.add_argument('--startup-admit', action='store_true', help='no-op safety gate for Hyprland autostart')
    parser.add_argument('--standby-epoch', type=int)
    args = parser.parse_args(argv)
    if args.startup_admit:
        marker = RUN_DIR / 'tensor-visual-standby.json'
        return 0 if not marker.exists() and not marker.is_symlink() and _lease_available() else 75
    if not _positive_int(args.standby_epoch):
        parser.error('--standby-epoch must be a positive integer')
    if args.run:
        return _run_cli(args.standby_epoch)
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
