#!/usr/bin/env python3
"""Capture a private, read-only inventory before desktop GPU reclamation.

This module NEVER signals processes, restarts applications, changes GPU settings,
changes displays, or enters standby. A later reclamation integration must record
actual terminations separately before any app restoration is authorized.

Usage: gpu-app-checkpoint.py --standby-epoch EPOCH
The epoch is the mtime_ns of the verified `standby\n` controller marker.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time

SCHEMA = 1
DEFAULT_RUN_DIR = Path(f'/run/user/{os.getuid()}')
CHECKPOINT_DIR = 'gpu-app-checkpoints'
MARKER = 'tensor-visual-standby.json'
LOCK = 'tensor-visual-standby.lock'
BOUNDARIES = frozenset({
    'Hyprland', 'Xwayland', 'Xorg', 'uwsm', 'systemd', 'agetty', 'login',
    'sshd', 'bash', 'zsh', 'fish', 'sh', 'dbus-broker', 'dbus-daemon',
})
PROTECTED = frozenset({
    'Hyprland', 'Xwayland', 'Xorg', 'uwsm', 'systemd', 'agetty', 'login',
    'sshd', 'dbus-broker', 'dbus-daemon', 'hypridle', 'hyprlock',
})


class CheckpointError(RuntimeError):
    """Fail closed when checkpoint identity or standby authorization is uncertain."""


def _private_file(path: Path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except OSError as exc:
        raise CheckpointError(f'Cannot open controller file: {path.name}') from exc
    info = os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) & 0o077 or info.st_nlink != 1):
        os.close(fd)
        raise CheckpointError(f'Unsafe controller file: {path.name}')
    return os.fdopen(fd, 'rb')


@contextmanager
def standby_guard(run_dir: Path, epoch: int):
    """Pin an exact visual standby epoch against a concurrent Ctrl+L resume."""
    if type(epoch) is not int or epoch <= 0:
        raise CheckpointError('A positive standby epoch is required')
    run_dir = Path(run_dir)
    with _private_file(run_dir / LOCK) as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise CheckpointError('Standby is transitioning') from exc
        with _private_file(run_dir / MARKER) as marker:
            if (os.fstat(marker.fileno()).st_mtime_ns != epoch
                    or marker.read(16) != b'standby\n'):
                raise CheckpointError('Standby ended or changed epochs')
        yield


def _json_command(argv: list[str], *, env: dict[str, str]) -> list[dict]:
    try:
        result = subprocess.run(argv, check=True, capture_output=True, text=True,
                                timeout=5, env=env)
        value = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise CheckpointError(f'Cannot collect desktop data: {argv[0]}') from exc
    if not isinstance(value, list):
        raise CheckpointError(f'Malformed desktop data: {argv[0]}')
    return value


def hypr_snapshot(run_dir: Path) -> tuple[list[dict], list[dict]]:
    env = os.environ.copy()
    env['XDG_RUNTIME_DIR'] = str(run_dir)
    instances = _json_command(['hyprctl', '-j', 'instances'], env=env)
    try:
        instance = max(instances, key=lambda item: item['time'])
        env['HYPRLAND_INSTANCE_SIGNATURE'] = instance['instance']
        env['WAYLAND_DISPLAY'] = instance['wl_socket']
    except (KeyError, TypeError, ValueError) as exc:
        raise CheckpointError('No live Hyprland compositor for a window checkpoint') from exc
    windows = _json_command(['hyprctl', '-j', 'clients'], env=env)
    monitors = _json_command(['hyprctl', '-j', 'monitors'], env=env)
    return windows, monitors


def gpu_snapshot() -> list[dict]:
    try:
        result = subprocess.run(['/usr/bin/nvidia-smi', 'pmon', '-c', '1'],
                                capture_output=True, text=True, check=True, timeout=5)
    except (OSError, subprocess.SubprocessError) as exc:
        raise CheckpointError('NVIDIA process inventory unavailable') from exc
    lines = result.stdout.splitlines()
    if not any(line.startswith('# gpu') for line in lines):
        raise CheckpointError('Malformed NVIDIA process inventory')
    by_pid: dict[int, set[str]] = {}
    for line in lines:
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        fields = line.split()
        if len(fields) < 3 or not fields[0].isdigit():
            raise CheckpointError('Malformed NVIDIA process row')
        if fields[1] == '-':
            continue
        if not fields[1].isdigit():
            raise CheckpointError('Malformed NVIDIA process PID')
        by_pid.setdefault(int(fields[1]), set()).add(fields[2])
    return [{'pid': pid, 'types': sorted(types)} for pid, types in sorted(by_pid.items())]


def _proc_stat(raw: str) -> tuple[int, int, int]:
    # /proc/PID/stat's comm is parenthesized and can contain spaces/parentheses.
    end = raw.rfind(') ')
    if end < 0:
        raise ValueError('Malformed process stat')
    fields = raw[end + 2:].split()  # field 3 onward
    if len(fields) <= 19:
        raise ValueError('Short process stat')
    return int(fields[1]), int(fields[2]), int(fields[19])


def process_snapshot(proc_root: Path = Path('/proc')) -> dict[int, dict]:
    """Gather same-UID identities only; never store argv or environment secrets."""
    result = {}
    for item in proc_root.iterdir():
        if not item.name.isdecimal():
            continue
        try:
            if item.stat().st_uid != os.geteuid():
                continue
            pid = int(item.name)
            ppid, pgid, start = _proc_stat((item / 'stat').read_text())
            if start <= 0:
                continue
            comm = (item / 'comm').read_text().strip()
            cgroup = (item / 'cgroup').read_text().strip()
            try:
                exe = os.readlink(item / 'exe').removesuffix(' (deleted)')
            except OSError:
                exe = None
        except (OSError, ValueError, IndexError):
            continue  # A process exited or became inaccessible during discovery.
        result[pid] = {'pid': pid, 'ppid': ppid, 'pgid': pgid,
                       'start_ticks': start, 'comm': comm, 'exe': exe,
                       'cgroup': cgroup}
    return result


def _lineage(table: dict[int, dict], pid: int) -> list[dict]:
    found, seen = [], set()
    while pid in table and pid not in seen and len(found) < 32:
        seen.add(pid)
        proc = table[pid]
        found.append(proc)
        pid = proc['ppid']
    return found


def _group(table: dict[int, dict], pid: int) -> tuple[str | None, str | None, dict | None]:
    if pid not in table:
        return None, None, None
    item = table[pid]
    # User-manager units are more reliable than the helper's own executable.
    units = [segment for segment in item['cgroup'].split('/')
             if segment.endswith(('.scope', '.service')) and not segment.startswith('session-')]
    if 'app.slice' in item['cgroup'] and units:
        unit = units[-1]
        return 'unit:' + unit, unit, item
    lineage = _lineage(table, pid)
    root = lineage[0]
    for parent in lineage[1:]:
        if parent['comm'] in BOUNDARIES:
            break
        root = parent
    return f"process:{root['pid']}:{root['start_ticks']}", None, root


def build_snapshot(*, epoch: int, boot_id: str, gpu: list[dict],
                   windows: list[dict], monitors: list[dict],
                   processes: dict[int, dict], now_ns: int | None = None) -> dict:
    """Pure transformation, testable without a GPU or graphical session."""
    if (not isinstance(boot_id, str) or
            not re.fullmatch(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', boot_id)):
        raise CheckpointError('Invalid Linux boot ID')
    if type(epoch) is not int or epoch <= 0:
        raise CheckpointError('Invalid standby epoch')
    monitor_names = {m.get('id'): m.get('name') for m in monitors if isinstance(m, dict)}
    selected: set[int] = set()
    groups: dict[str, dict] = {}

    def include(pid: int) -> tuple[str | None, dict | None]:
        selected.update(proc['pid'] for proc in _lineage(processes, pid))
        group_id, unit, root = _group(processes, pid)
        if group_id is not None and group_id not in groups:
            groups[group_id] = {
                'id': group_id,
                'unit': unit,
                'root_pid': root['pid'],
                'root_start_ticks': root['start_ticks'],
                'root_comm': root['comm'],
                'root_exe': root['exe'],
                'gpu_pids': [],
                'windows': [],
                'protected': root['comm'] in PROTECTED,
            }
        return group_id, root

    gpu_entries = []
    for item in gpu:
        pid = item['pid']
        group_id, _ = include(pid)
        proc = processes.get(pid)
        gpu_entries.append({'pid': pid, 'types': item['types'],
                            'start_ticks': proc['start_ticks'] if proc else None,
                            'group_id': group_id})
        if group_id is not None:
            groups[group_id]['gpu_pids'].append(pid)

    def valid_geometry_pair(value, *, positive=False):
        if (not isinstance(value, (list, tuple)) or len(value) != 2
                or not all(type(n) is int for n in value)
                or (positive and not all(n > 0 for n in value))):
            return None
        return list(value)

    window_entries = []
    for window in windows:
        if not isinstance(window, dict) or type(window.get('pid')) is not int:
            continue
        pid = window['pid']
        group_id, _ = include(pid)
        workspace = window.get('workspace') or {}
        if not isinstance(workspace, dict):
            workspace = {}
        monitor_id = window.get('monitor')
        entry = {
            'address': str(window.get('address', ''))[:128],
            'pid': pid,
            'start_ticks': processes.get(pid, {}).get('start_ticks'),
            'group_id': group_id,
            'class': str(window.get('class', ''))[:256],
            'title': str(window.get('title', ''))[:512],
            'workspace_id': workspace.get('id'),
            'workspace_name': workspace.get('name'),
            'monitor_id': monitor_id,
            'monitor_name': monitor_names.get(monitor_id),
            'at': valid_geometry_pair(window.get('at')),
            'size': valid_geometry_pair(window.get('size'), positive=True),
            'floating': bool(window.get('floating', False)),
            'fullscreen': window.get('fullscreen'),
            'xwayland': bool(window.get('xwayland', False)),
            'mapped': bool(window.get('mapped', True)),
        }
        window_entries.append(entry)
        if group_id is not None:
            groups[group_id]['windows'].append(entry['address'])

    return {
        'schema': SCHEMA, 'purpose': 'inventory-only',
        'boot_id': boot_id, 'standby_epoch_ns': epoch,
        'captured_at_ns': now_ns if now_ns is not None else time.time_ns(),
        'uid': os.geteuid(),
        'gpu_clients': gpu_entries,
        'windows': window_entries,
        'applications': sorted(groups.values(), key=lambda group: group['id']),
        'processes': [processes[pid] for pid in sorted(selected) if pid in processes],
        'missing_processes': sorted({item['pid'] for item in gpu}
                                    - processes.keys()),
    }


def _checkpoint_directory(run_dir: Path) -> Path:
    directory = run_dir / CHECKPOINT_DIR
    if directory.is_symlink():
        raise CheckpointError('Checkpoint directory must not be a symlink')
    directory.mkdir(mode=0o700, exist_ok=True)
    info = directory.stat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise CheckpointError('Checkpoint directory must be user-owned 0700')
    return directory


def _validate_existing(path: Path, epoch: int, boot_id: str) -> None:
    with _private_file(path) as file:
        try:
            old = json.load(file)
        except (ValueError, UnicodeDecodeError) as exc:
            raise CheckpointError('Existing checkpoint is corrupt; not overwriting') from exc
    if (old.get('schema') != SCHEMA or old.get('purpose') != 'inventory-only'
            or old.get('boot_id') != boot_id or old.get('standby_epoch_ns') != epoch
            or old.get('uid') != os.geteuid()):
        raise CheckpointError('Existing checkpoint has conflicting identity')


def _save_once(directory: Path, snapshot: dict) -> Path:
    """Durable, atomic, no-clobber create. Preserve the first pre-purge view."""
    epoch = snapshot['standby_epoch_ns']
    boot_id = snapshot['boot_id']
    path = directory / f'{boot_id}-{epoch}.json'
    if path.exists() or path.is_symlink():
        _validate_existing(path, epoch, boot_id)
        return path
    fd, temporary = tempfile.mkstemp(prefix='.checkpoint-', dir=directory)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as out:
            fd = -1
            json.dump(snapshot, out, sort_keys=True, separators=(',', ':'))
            out.write('\n')
            out.flush()
            os.fsync(out.fileno())
        try:
            os.link(temporary, path)  # Atomic no-replace; never erase original inventory.
        except FileExistsError:
            _validate_existing(path, epoch, boot_id)
        dir_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    finally:
        if fd >= 0:
            os.close(fd)
        Path(temporary).unlink(missing_ok=True)
    return path


def capture(*, run_dir: Path = DEFAULT_RUN_DIR, epoch: int) -> Path:
    """Record the inventory only while the exact standby epoch is still valid."""
    run_dir = Path(run_dir)
    with standby_guard(run_dir, epoch):
        boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        directory = _checkpoint_directory(run_dir)
        path = directory / f'{boot_id}-{epoch}.json'
        if path.exists() or path.is_symlink():
            _validate_existing(path, epoch, boot_id)
            return path
        gpu = gpu_snapshot()
        windows, monitors = hypr_snapshot(run_dir)
        processes = process_snapshot()
        snapshot = build_snapshot(epoch=epoch, boot_id=boot_id, gpu=gpu,
                                  windows=windows, monitors=monitors,
                                  processes=processes)
        return _save_once(directory, snapshot)



# This is a record of attempted and observed process termination, not a
# capability to restart an app. Restoration has a separate admission policy.
RECLAMATION_SCHEMA = 1
RECLAMATION_PURPOSE = 'reclamation-evidence-only'


class ReclamationJournal:
    """Atomic, private, epoch-bound record of signal delivery and observed exits.

    A durable pre-signal intent closes the otherwise invisible crash window.
    An unconfirmed intent is *never* evidence that an application exited.
    Only a successfully dispatched signal followed by PID/start-time exit
    observation can produce `exit_observed_at_ns`.
    """

    def __init__(self, *, run_dir: Path, epoch: int, approved: dict[int, int | None]):
        self.run_dir = Path(run_dir)
        self.epoch = epoch
        if (type(epoch) is not int or epoch <= 0 or not isinstance(approved, dict)
                or any(type(pid) is not int or pid <= 0
                       or (ticks is not None and (type(ticks) is not int or ticks <= 0))
                       for pid, ticks in approved.items())):
            raise CheckpointError('Invalid reclamation journal identity')
        self.approved = approved.copy()
        with standby_guard(self.run_dir, epoch):
            self.boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
            directory = _checkpoint_directory(self.run_dir)
            # Only a pre-existing, validated inventory can authorize evidence.
            _validate_existing(directory / f'{self.boot_id}-{epoch}.json',
                               epoch, self.boot_id)
            self.path = directory / f'{self.boot_id}-{epoch}.reclamation.json'
            if self.path.exists() or self.path.is_symlink():
                self.state = self._load()
            else:
                self.state = {
                    'schema': RECLAMATION_SCHEMA, 'purpose': RECLAMATION_PURPOSE,
                    'uid': os.geteuid(), 'boot_id': self.boot_id,
                    'standby_epoch_ns': epoch, 'entries': {},
                }
                self._store()

    def _validate(self, state: dict):
        if (not isinstance(state, dict) or state.get('schema') != RECLAMATION_SCHEMA
                or state.get('purpose') != RECLAMATION_PURPOSE
                or state.get('uid') != os.geteuid()
                or state.get('boot_id') != self.boot_id
                or state.get('standby_epoch_ns') != self.epoch
                or not isinstance(state.get('entries'), dict)
                or len(state['entries']) > 1024):
            raise CheckpointError('Invalid or conflicting reclamation evidence')
        for key, entry in state['entries'].items():
            if (not key.isdecimal() or not isinstance(entry, dict)
                    or int(key) not in self.approved
                    or entry.get('start_ticks') != self.approved[int(key)]
                    or type(entry.get('start_ticks')) is not int
                    or not isinstance(entry.get('attempts'), list)
                    or len(entry['attempts']) > 16):
                raise CheckpointError('Ambiguous reclamation process identity')
            for attempt in entry['attempts']:
                if (not isinstance(attempt, dict)
                        or attempt.get('signal') not in ('SIGTERM', 'SIGKILL')
                        or attempt.get('status') not in ('intent', 'sent', 'not-delivered')
                        or type(attempt.get('intent_at_ns')) is not int
                        or (attempt.get('sent_at_ns') is not None
                            and type(attempt['sent_at_ns']) is not int)):
                    raise CheckpointError('Malformed reclamation signal evidence')
                if (attempt['status'] == 'sent') != (attempt.get('sent_at_ns') is not None):
                    raise CheckpointError('Contradictory signal delivery evidence')
            exit_at = entry.get('exit_observed_at_ns')
            if exit_at is not None and (type(exit_at) is not int
                                        or not any(a['status'] == 'sent' for a in entry['attempts'])):
                raise CheckpointError('Exit recorded without a delivered signal')

    def _load(self):
        with _private_file(self.path) as handle:
            try:
                state = json.load(handle)
            except (ValueError, UnicodeError) as exc:
                raise CheckpointError('Reclamation evidence is corrupt') from exc
        self._validate(state)
        return state

    def _store(self):
        directory = self.path.parent
        # Refuse to replace a malicious or hard-linked journal file.
        if self.path.exists() or self.path.is_symlink():
            with _private_file(self.path):
                pass
        fd, temporary = tempfile.mkstemp(prefix='.reclamation-', dir=directory)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, 'w', encoding='utf-8') as output:
                fd = -1
                json.dump(self.state, output, sort_keys=True, separators=(',', ':'))
                output.write('\n')
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, self.path)
            dir_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        finally:
            if fd >= 0:
                os.close(fd)
            Path(temporary).unlink(missing_ok=True)

    def intent(self, pid: int, start_ticks: int, signal_name: str) -> int:
        if (type(pid) is not int or self.approved.get(pid) != start_ticks
                or type(start_ticks) is not int or signal_name not in ('SIGTERM', 'SIGKILL')):
            raise CheckpointError('Process was not authorized by the checkpoint')
        # Re-read on each update to preserve events from an earlier reclaim pass.
        self.state = self._load()
        entry = self.state['entries'].setdefault(str(pid), {
            'start_ticks': start_ticks, 'attempts': [], 'exit_observed_at_ns': None,
        })
        if entry['exit_observed_at_ns'] is not None or len(entry['attempts']) >= 16:
            raise CheckpointError('Reclamation evidence already final or exhausted')
        entry['attempts'].append({
            'signal': signal_name, 'status': 'intent',
            'intent_at_ns': time.time_ns(), 'sent_at_ns': None,
        })
        index = len(entry['attempts']) - 1
        self._store()  # Must succeed before the signal is dispatched.
        return index

    def delivery(self, pid: int, index: int, sent: bool):
        self.state = self._load()
        entry = self.state['entries'].get(str(pid))
        if not entry or type(index) is not int or not 0 <= index < len(entry['attempts']):
            raise CheckpointError('Unknown reclamation signal intent')
        attempt = entry['attempts'][index]
        if attempt['status'] != 'intent' or type(sent) is not bool:
            raise CheckpointError('Reclamation signal intent was already completed')
        attempt['status'] = 'sent' if sent else 'not-delivered'
        attempt['sent_at_ns'] = time.time_ns() if sent else None
        self._store()

    def observe_exit(self, pid: int, proc_root: Path = Path('/proc')) -> bool:
        """Only confirm that the *original* process exited, never a new PID owner."""
        self.state = self._load()
        entry = self.state['entries'].get(str(pid))
        if not entry or not any(a['status'] == 'sent' for a in entry['attempts']):
            return False
        if entry['exit_observed_at_ns'] is not None:
            return True
        try:
            raw = (Path(proc_root) / str(pid) / 'stat').read_text()
        except FileNotFoundError:
            exited = True
        except OSError:
            return False  # Unknown is not evidence of exit.
        else:
            try:
                close = raw.rfind(') ')
                fields = raw[close + 2:].split() if close > 0 else []
                if len(fields) <= 19:
                    return False
                exited = fields[0] in ('Z', 'X') or int(fields[19]) != entry['start_ticks']
            except (IndexError, ValueError):
                return False
        if exited:
            entry['exit_observed_at_ns'] = time.time_ns()
            self._store()
        return exited

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--standby-epoch', type=int, required=True,
                        help='mtime_ns of current verified visual standby marker')
    args = parser.parse_args(argv)
    try:
        path = capture(epoch=args.standby_epoch)
    except (CheckpointError, OSError) as exc:
        print(f'GPU app checkpoint refused: {exc}', file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
