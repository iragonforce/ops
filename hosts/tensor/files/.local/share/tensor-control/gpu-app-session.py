#!/usr/bin/env python3
"""Capture the *pre-standby* desktop and recover allowlisted missing apps on wake.

No saved argv, title, environment or executable is used as a launch command.
Session evidence is replaced at each standby entry: an older termination journal
must never resurrect apps that were already closed before the latest standby.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time

RUN_DIR = Path(f'/run/user/{os.getuid()}')
SESSION = 'pre-standby-session.json'
SCHEMA = 1
WALLPAPER_UNIT = 'wallpaper-engine-sync.service'
BAR_UNIT = 'quickshell-bar.service'

# Match only known window classes to fixed launchers. A window with an unknown
# class is not an authorization to replay its command line.
WINDOW_CLASSES = {
    'org.kde.dolphin': 'dolphin', 'steam': 'steam',
    'obsidian': 'obsidian', 'md.obsidian.obsidian': 'obsidian',
    'com.mitchellh.ghostty': 'ghostty',
    'com.btop.term': 'btop-term',
    'zen': 'zen-browser',
    'telegramdesktop': 'telegram',
    'openrgb': 'openrgb-client',
    'bitwarden': 'bitwarden',
    'chatgpt': 'chatgpt',
    'proton-mail': 'proton-mail',
    'com.nousresearch.hermes': 'hermes',
}
# Tray or windowless apps: a pre-standby live process is meaningful even when
# Hyprland has no mapped window for it. OpenRGB is deliberately not here: the
# long-running SDK service MUST NOT imply that its GUI was open.
TRAY_COMM = {
    'Telegram': 'telegram',
    'bitwarden-app': 'bitwarden',
    'steam': 'steam',
    'swaync': 'swaync-service',
}
WINDOW_COMM = {
    'dolphin': frozenset({'dolphin'}),
    'obsidian': frozenset({'obsidian', 'electron', 'electron43'}),
    'steam': frozenset({'steam', 'steamwebhelper'}),
    'ghostty': frozenset({'ghostty'}),
    'btop-term': frozenset({'ghostty'}),
    'zen-browser': frozenset({'zen-bin'}),
    'telegram': frozenset({'Telegram'}),
    'openrgb-client': frozenset({'openrgb'}),
    'bitwarden': frozenset({'bitwarden-app'}),
    'chatgpt': frozenset({'ChatGPT'}),
    'proton-mail': frozenset({'Proton Mail', 'proton-mail'}),
    'hermes': frozenset({'Hermes', 'hermes'}),
}
RUNNING_COMM = {
    'ghostty': 'ghostty', 'zen-bin': 'zen-browser',
    'Telegram': 'telegram', 'bitwarden-app': 'bitwarden',
    'ChatGPT': 'chatgpt', 'Proton Mail': 'proton-mail',
    'Hermes': 'hermes', 'dolphin': 'dolphin', 'obsidian': 'obsidian',
    'hermes': 'hermes', 'steam': 'steam', 'swaync': 'swaync-service',
}
EXCLUDED = frozenset({'linux-wallpaperengine', 'explorer.exe', 'steamwebhelper',
                      'quickshell', 'qs', 'Hyprland', 'Xwayland'})


def restore_module():
    path = Path(__file__).with_name('gpu-app-restore.py')
    spec = importlib.util.spec_from_file_location('gpu_app_session_restore_runtime', path)
    if spec is None or spec.loader is None:
        raise RuntimeError('Restore runtime unavailable')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _path(run_dir: Path, restore) -> Path:
    return restore._directory(run_dir) / SESSION


def _boot() -> str:
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()


def _process(pid: int, proc_root: Path = Path('/proc')) -> dict | None:
    if type(pid) is not int or pid <= 0:
        return None
    item = proc_root / str(pid)
    try:
        if item.stat().st_uid != os.geteuid():
            return None
        raw = (item / 'stat').read_text()
        after = raw.rsplit(')', 1)[1].split()
        if len(after) <= 19 or after[0] in ('Z', 'X'):
            return None
        ticks = int(after[19])
        ppid = int(after[1])
        comm = (item / 'comm').read_text().strip()
        exe = os.readlink(item / 'exe').removesuffix(' (deleted)')
        if ticks <= 0 or not exe.startswith('/') or not comm:
            return None
        return {'pid': pid, 'start_ticks': ticks, 'ppid': ppid,
                'comm': comm, 'exe': exe}
    except (OSError, ValueError, IndexError):
        return None


def _window_pair(value, *, positive=False):
    if (not isinstance(value, (list, tuple)) or len(value) != 2
            or not all(type(n) is int for n in value)
            or (positive and not all(n > 0 for n in value))):
        return None
    return list(value)


def _observed_apps(windows: list, *, proc_root: Path = Path('/proc')) -> list[dict]:
    if not isinstance(windows, list):
        raise RuntimeError('Cannot verify pre-standby desktop windows')
    observed: dict[str, dict] = {}
    for window in windows:
        if not isinstance(window, dict):
            continue
        klass = window.get('class')
        if not isinstance(klass, str):
            continue
        launcher = WINDOW_CLASSES.get(klass.lower())
        workspace = window.get('workspace')
        if (not launcher or not window.get('mapped', True) or window.get('hidden')
                or (isinstance(workspace, dict) and workspace.get('name') == 'special:dolphin-warm')):
            continue
        proc = _process(window.get('pid'), proc_root)
        if (proc is None or (proc['comm'] in EXCLUDED and launcher != 'steam')
                or proc['comm'] not in WINDOW_COMM[launcher]):
            continue
        entry = observed.setdefault(launcher, {
            'launcher': launcher, 'pid': proc['pid'], 'start_ticks': proc['start_ticks'],
            'comm': proc['comm'], 'exe': proc['exe'], 'class': klass,
            'windows': [],
        })
        if not isinstance(workspace, dict):
            workspace = {}
        name = workspace.get('name')
        entry['windows'].append({
            'class': klass[:256],
            # Record only a fixed role, never window titles. Steam maps other
            # same-class startup dialogs before its actual library window.
            'steam_main': launcher == 'steam' and window.get('title') == 'Steam',
            'workspace_id': workspace.get('id') if type(workspace.get('id')) is int else None,
            'workspace_name': name[:128] if isinstance(name, str) else None,
            'monitor_id': window.get('monitor') if type(window.get('monitor')) is int else None,
            'at': _window_pair(window.get('at')),
            'size': _window_pair(window.get('size'), positive=True),
            'floating': bool(window.get('floating', False)),
            'fullscreen_client': window.get('fullscreenClient'),
            'fullscreen': window.get('fullscreen') if type(window.get('fullscreen')) is int else 0,
        })
    # Tray apps may have no Hyprland window. Only record outer processes, not
    # helpers that inherit the same process name from an already-recorded parent.
    for item in proc_root.iterdir():
        if not item.name.isdecimal():
            continue
        proc = _process(int(item.name), proc_root)
        if proc is None:
            continue
        launcher = TRAY_COMM.get(proc['comm'])
        if not launcher or launcher in observed:
            continue
        parent = _process(proc['ppid'], proc_root)
        if parent is not None and parent['comm'] == proc['comm']:
            continue
        observed[launcher] = {
            'launcher': launcher, 'pid': proc['pid'], 'start_ticks': proc['start_ticks'],
            'comm': proc['comm'], 'exe': proc['exe'], 'class': None,
        }
    return [observed[k] for k in sorted(observed)]



def current_app_processes(proc_root: Path = Path('/proc')) -> list[dict]:
    result = []
    for item in proc_root.iterdir():
        if not item.name.isdecimal():
            continue
        proc = _process(int(item.name), proc_root)
        if proc is not None and proc['comm'] in RUNNING_COMM:
            result.append({'launcher': RUNNING_COMM[proc['comm']], **proc})
    return result

def unit_active(unit, *, run=subprocess.run) -> bool:
    result = run(['/usr/bin/systemctl', '--user', 'is-active', '--quiet', unit],
                 capture_output=True, text=True, timeout=5)
    if result.returncode == 0:
        return True
    if result.returncode == 3:  # inactive or failed
        return False
    raise RuntimeError(f'{unit} service state unavailable')


def wallpaper_active(*, run=subprocess.run) -> bool:
    return unit_active(WALLPAPER_UNIT, run=run)


def renderer_running(*, proc_root: Path = Path('/proc')) -> bool:
    """Use the verified executable, not a substring match on command lines."""
    for item in proc_root.iterdir():
        if not item.name.isdecimal():
            continue
        try:
            if item.stat().st_uid != os.geteuid():
                continue
            if Path(os.readlink(item / 'exe')).name == 'linux-wallpaperengine':
                return True
        except (OSError, ValueError):
            continue
    return False


def restore_wallpaper(*, run=subprocess.run, is_running=None, sleep=time.sleep) -> None:
    """Only invoked after the GPU lease is normal and the seat is awake."""
    is_running = is_running or renderer_running
    active = wallpaper_active(run=run)
    if active and is_running():
        return
    command = 'restart' if active else 'start'
    run(['/usr/bin/systemctl', '--user', command, WALLPAPER_UNIT],
        check=True, capture_output=True, text=True, timeout=25)
    for _ in range(20):
        if wallpaper_active(run=run) and is_running():
            return
        sleep(0.25)
    raise RuntimeError('Wallpaper Engine service started without a renderer')


def capture_pre_standby(*, run_dir: Path = RUN_DIR, desktop_context=None,
                        observe=None, wallpaper_state=None, bar_state=None) -> dict:
    """Call while the standby transition lock is held and *before* DPMS off."""
    restore = restore_module()
    if desktop_context is None:
        desktop_context = restore._desktop_context
    if observe is None:
        observe = _observed_apps
    marker = Path(run_dir) / 'tensor-visual-standby.json'
    if marker.exists() or marker.is_symlink():
        raise RuntimeError('Already entering standby')
    was_active = (wallpaper_state or wallpaper_active)()
    if type(was_active) is not bool:
        raise RuntimeError('Unverified pre-standby Wallpaper Engine state')
    bar_was_active = bar_state() if bar_state else unit_active(BAR_UNIT)
    desktop_env, windows = desktop_context(run_dir)
    entries = observe(windows)
    # Monitor IDs may be renumbered; preserve physical connector names too.
    try:
        cp = subprocess.run(['hyprctl', '-j', 'monitors'], env=desktop_env, check=True,
                            capture_output=True, text=True, timeout=3)
        monitors = json.loads(cp.stdout)
        names = {m['id']: m['name'] for m in monitors if isinstance(m, dict)
                 and type(m.get('id')) is int and isinstance(m.get('name'), str)}
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        names = {}
    for entry in entries if isinstance(entries, list) else []:
        for window in entry.get('windows', []) if isinstance(entry, dict) else []:
            if isinstance(window, dict):
                window['monitor_name'] = names.get(window.get('monitor_id'))
    if not isinstance(entries, list):
        raise RuntimeError('Invalid pre-standby application inventory')
    record = {'schema': SCHEMA, 'uid': os.geteuid(), 'boot_id': _boot(),
              'captured_at_ns': time.time_ns(), 'standby_epoch_ns': None,
              'wallpaper_was_active': was_active, 'bar_was_active': bar_was_active,
              'entries': entries}
    base = Path(run_dir) / restore.DIRECTORY
    base.mkdir(mode=0o700, exist_ok=True)
    restore._directory(run_dir)  # Reject symlink, public or foreign-owned directories.
    restore._atomic_json(_path(run_dir, restore), record)
    return record


def _read_session(run_dir: Path, restore) -> dict:
    result = restore._read_private_json(_path(run_dir, restore))
    if (result.get('schema') != SCHEMA or result.get('uid') != os.geteuid()
            or result.get('boot_id') != _boot()
            or type(result.get('captured_at_ns')) is not int
            or result['captured_at_ns'] <= 0 or not isinstance(result.get('entries'), list)
            or len(result['entries']) > len(WINDOW_CLASSES) + len(TRAY_COMM)
            or type(result.get('wallpaper_was_active', False)) is not bool
            or type(result.get('bar_was_active', False)) is not bool):
        raise RuntimeError('Invalid or obsolete pre-standby session')
    seen = set()
    for e in result['entries']:
        if (not isinstance(e, dict) or e.get('launcher') not in set(WINDOW_CLASSES.values()) | set(TRAY_COMM.values())
                or e['launcher'] in seen or type(e.get('pid')) is not int or e['pid'] <= 0
                or type(e.get('start_ticks')) is not int or e['start_ticks'] <= 0
                or not isinstance(e.get('comm'), str) or not isinstance(e.get('exe'), str)
                or not e['exe'].startswith('/') or len(e['exe']) > 4096
                or len(e['comm']) > 256 or
                (e.get('class') is not None and
                 (not isinstance(e['class'], str) or len(e['class']) > 256))):
            raise RuntimeError('Ambiguous pre-standby application')
        seen.add(e['launcher'])
    return result


def bind_standby_epoch(epoch: int, *, run_dir: Path = RUN_DIR) -> None:
    """Commit the epoch after the controller has written its final standby marker."""
    restore = restore_module()
    marker = Path(run_dir) / 'tensor-visual-standby.json'
    if (type(epoch) is not int or epoch <= 0 or marker.read_text() != 'standby\n'
            or marker.stat().st_mtime_ns != epoch):
        raise RuntimeError('Standby epoch changed before application snapshot was bound')
    record = _read_session(run_dir, restore)
    if record['standby_epoch_ns'] is not None:
        raise RuntimeError('Session has already been bound to a standby epoch')
    record['standby_epoch_ns'] = epoch
    restore._atomic_json(_path(run_dir, restore), record)


def session_present(epoch: int, *, run_dir: Path = RUN_DIR) -> bool:
    restore = restore_module()
    base = Path(run_dir) / restore.DIRECTORY
    if not base.exists() and not base.is_symlink():
        return False
    if not (base / SESSION).exists() and not (base / SESSION).is_symlink():
        return False
    return _read_session(run_dir, restore).get('standby_epoch_ns') == epoch


def supersede_legacy_restore(epoch: int, *, run_dir: Path = RUN_DIR) -> None:
    """Under the standby transition lock, invalidate older pending workers."""
    restore = restore_module()
    base = Path(run_dir) / restore.DIRECTORY
    if not base.exists() and not base.is_symlink():
        return
    restore._atomic_json(restore._request_path(run_dir), {
        'schema': restore.REQUEST_SCHEMA, 'uid': os.geteuid(),
        'boot_id': _boot(), 'standby_epoch_ns': epoch})


def has_reclamation(epoch: int, *, run_dir: Path = RUN_DIR) -> bool:
    # Presence only schedules verification. It never authorizes a launch.
    base = Path(run_dir) / 'gpu-app-checkpoints'
    return ((base / f'{_boot()}-{epoch}.reclamation.json').is_file()
            and session_present(epoch, run_dir=run_dir))


def request_session_restore(epoch: int, *, run_dir: Path = RUN_DIR,
                            run=subprocess.run, early=False) -> bool:
    restore = restore_module()
    record = _read_session(run_dir, restore)
    if record.get('standby_epoch_ns') != epoch:
        raise RuntimeError('Stale standby session')
    marker = Path(run_dir) / 'tensor-visual-standby.json'
    if early:
        with restore._awake_guard(run_dir, ready_epoch=epoch):
            pass
    elif marker.exists() or marker.is_symlink():
        raise RuntimeError('Cannot relaunch apps while standby recovery is active')
    # Idempotent even if the wake controller already invalidated older workers
    # while holding the standby lock.
    supersede_legacy_restore(epoch, run_dir=run_dir)
    if not record.get('bar_was_active') and not record.get('wallpaper_was_active', False) and (
            not record['entries'] or not has_reclamation(epoch, run_dir=run_dir)):
        return False
    command = ['/usr/bin/systemd-run', '--user', '--no-block', '--collect',
               f'--unit=gpu-session-restore-{epoch}', '--property=Restart=on-failure',
               '--property=RestartSec=3s', '--', '/usr/bin/python3', '-B',
               str(Path(__file__).resolve()), '--run', '--standby-epoch', str(epoch)]
    run(command, check=True, capture_output=True, text=True, timeout=8)
    return True


def _dispatch_file(run_dir: Path, epoch: int, restore) -> Path:
    return restore._directory(run_dir) / f'{_boot()}-{epoch}.session-dispatch.json'


def _reclaimed_launchers(record: dict, snapshot: dict, journal: dict) -> set[str]:
    """Permit relaunch only for a pre-standby app whose GPU group was killed.

    The restore module first validates the journal against its exact boot,
    epoch, GPU-client identity and delivered signal records. A vanished PID
    without a confirmed reclamation exit is never sufficient to relaunch.
    """
    if any(snapshot.get(key) != record.get(key)
           for key in ('boot_id', 'uid', 'standby_epoch_ns')):
        raise RuntimeError('Reclamation checkpoint is not this standby session')

    gpu_clients = {item['pid']: item for item in snapshot['gpu_clients']}
    killed_groups = {
        gpu_clients[int(pid)]['group_id']
        for pid, evidence in journal['entries'].items()
        if evidence.get('exit_observed_at_ns') is not None
        and any(attempt.get('status') == 'sent'
                for attempt in evidence.get('attempts', []))
        and gpu_clients[int(pid)].get('group_id') is not None
    }
    if not killed_groups:
        return set()

    eligible = set()
    for entry in record['entries']:
        pid, ticks = entry['pid'], entry['start_ticks']
        # A mapped window and its process root establish the app identity.
        # Do not let a conflicting GPU client group override either one.
        owner_groups = set()
        for window in snapshot['windows']:
            if (window.get('pid') == pid and window.get('start_ticks') == ticks
                    and isinstance(entry.get('class'), str)
                    and isinstance(window.get('class'), str)
                    and window['class'].casefold() == entry['class'].casefold()
                    and window.get('group_id')):
                owner_groups.add(window['group_id'])
        for group in snapshot['applications']:
            if (group.get('root_pid') == pid and group.get('root_start_ticks') == ticks
                    and group.get('id')):
                owner_groups.add(group['id'])
        if len(owner_groups) > 1:
            continue  # Conflicting snapshot identity: fail closed.
        gpu = gpu_clients.get(pid)
        direct_group = (gpu.get('group_id') if gpu
                        and gpu.get('start_ticks') == ticks else None)
        if direct_group and owner_groups and direct_group not in owner_groups:
            continue  # The GPU client cannot impersonate the mapped app.
        if (owner_groups | ({direct_group} if direct_group else set())) & killed_groups:
            eligible.add(entry['launcher'])
    return eligible


def _verified_reclamation(record: dict, *, epoch: int, run_dir: Path,
                          restore, evidence_reader=None) -> set[str]:
    """A standby with no GPU admission has no termination journal."""
    base = restore._directory(run_dir)
    journal_path = base / f"{record['boot_id']}-{epoch}.reclamation.json"
    if not journal_path.exists() and not journal_path.is_symlink():
        return set()
    reader = evidence_reader or restore.read_evidence
    snapshot, journal = reader(run_dir=run_dir, epoch=epoch)
    return _reclaimed_launchers(record, snapshot, journal)


def restore_session_once(*, epoch: int, run_dir: Path = RUN_DIR,
                         run=subprocess.run, lease_available=None,
                         desktop_context=None, process_status=None,
                         list_processes=None, evidence_reader=None,
                         wallpaper_restore=None) -> str:
    restore = restore_module()
    if lease_available is None:
        lease_available = restore._lease_available
    if desktop_context is None:
        desktop_context = restore._desktop_context
    if process_status is None:
        process_status = restore.original_identity_status
    if list_processes is None:
        list_processes = current_app_processes
    with restore._dispatch_guard(run_dir), restore._awake_guard(run_dir, ready_epoch=epoch):
        record = _read_session(run_dir, restore)
        if record.get('standby_epoch_ns') != epoch:
            return 'superseded'
        if not lease_available():
            return 'deferred'

        # Start, never restart. Restore the reserved area before placing windows
        # instead of waiting for the display link stability interval.
        if record.get('bar_was_active'):
            try:
                if not unit_active(BAR_UNIT, run=run):
                    run(['/usr/bin/systemctl', '--user', '--no-block', 'start', BAR_UNIT],
                        check=True, capture_output=True, text=True, timeout=3)
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                print(f'Early bar recovery deferred: {type(exc).__name__}', file=sys.stderr)

        def finish():
            if record.get('wallpaper_was_active', False):
                if (Path(run_dir) / 'tensor-visual-standby.json').exists():
                    return 'lighting'
                if not lease_available():
                    return 'deferred'
                (wallpaper_restore or restore_wallpaper)(run=run)
            return 'done'

        reclaimed = _verified_reclamation(record, epoch=epoch, run_dir=run_dir,
                                          restore=restore, evidence_reader=evidence_reader)
        if not reclaimed:
            return finish()
        state_file = _dispatch_file(run_dir, epoch, restore)
        state: dict = (restore._read_private_json(state_file)
                 if state_file.exists() or state_file.is_symlink()
                 else {'schema': SCHEMA, 'uid': os.geteuid(), 'boot_id': _boot(),
                       'standby_epoch_ns': epoch,
                       'captured_at_ns': record['captured_at_ns'], 'attempted': []})
        if (any(state.get(k) != record[k] for k in ('uid', 'boot_id', 'standby_epoch_ns', 'captured_at_ns'))
                or state.get('schema') != SCHEMA or not isinstance(state.get('attempted'), list)
                or any(not isinstance(v, str) or v not in set(WINDOW_CLASSES.values()) | set(TRAY_COMM.values())
                       for v in state['attempted'])
                or len(set(state['attempted'])) != len(state['attempted'])):
            raise RuntimeError('Invalid session dispatch record')
        # A launcher reservation protects against duplicates, but only an
        # accepted launch can authorize layout. Queue visible apps before tray.
        state.setdefault('accepted', [])
        if (not isinstance(state['accepted'], list)
                or any(k not in state['attempted'] for k in state['accepted'])):
            raise RuntimeError('Invalid accepted launch record')
        for entry in sorted(record['entries'], key=lambda e: (not e.get('windows'), e['launcher'] == 'btop-term')):
            launcher = entry['launcher']
            if launcher not in reclaimed or launcher in state['attempted']:
                continue
            if (launcher != 'openrgb-client'
                    and process_status(entry['pid'], entry['start_ticks']) != 'exited'):
                continue
            # Recheck after any launch. Do not launch a second instance if another
            # process or mapped window already replaced the original one.
            env, windows = desktop_context(run_dir)
            if not lease_available():
                return 'deferred'
            current = list_processes()
            if launcher == 'openrgb-client':
                exists = any(isinstance(w, dict) and str(w.get('class', '')).lower() == 'openrgb' for w in windows)
            else:
                exists = any(isinstance(w, dict) and isinstance(w.get('class'), str)
                             and WINDOW_CLASSES.get(w['class'].lower()) == launcher for w in windows)
                # A portrait btop also runs as ghostty; that process alone
                # must not suppress the main terminal on another workspace.
                btop_pids = {w.get('pid') for w in windows if isinstance(w, dict)
                             and w.get('class') == 'com.btop.term'}
                exists |= any(p.get('launcher') == launcher and not (
                    launcher == 'ghostty' and p.get('pid') in btop_pids and p.get('pid'))
                    for p in current)
            if exists:
                # The warm supervisor may already have recreated the closed
                # Dolphin. Only adopt a unique parked replacement, never a
                # foreground window the owner opened independently.
                if launcher == 'dolphin' and entry.get('windows'):
                    matches = [w for w in windows if isinstance(w, dict)
                               and w.get('class') == 'org.kde.dolphin']
                    if (len(matches) == 1 and matches[0].get('pid') != entry['pid']
                            and (matches[0].get('workspace') or {}).get('name') == 'special:dolphin-warm'
                            and any(p.get('launcher') == 'dolphin' and p.get('pid') == matches[0].get('pid')
                                    for p in current)):
                        state['attempted'].append(launcher)
                        state['accepted'].append(launcher)
                        state['parked_address'] = matches[0].get('address')
                        restore._atomic_json(state_file, state)
                continue
            state['attempted'].append(launcher)
            restore._atomic_json(state_file, state)
            try:
                command = restore._launch_command(launcher, launcher, epoch, env)
                run(command, check=True, capture_output=True, text=True, timeout=8)
                if entry.get('windows'):
                    state['accepted'].append(launcher)
                    restore._atomic_json(state_file, state)
            except (OSError, subprocess.SubprocessError, restore.RestoreError) as exc:
                print(f'Pre-standby GUI relaunch not verified: {launcher}: {type(exc).__name__}', file=sys.stderr)
        if state['accepted'] and not state.get('layout_queued'):
            # The launcher is asynchronous. Give mapped windows a bounded period
            # to appear; this worker never re-launches or kills processes.
            try:
                run(['/usr/bin/systemd-run', '--user', '--no-block', '--collect',
                     f'--unit=gpu-window-layout-{epoch}', '--', '/usr/bin/python3', '-B',
                     str(Path(__file__).with_name('gpu-window-layout.py')),
                     '--standby-epoch', str(epoch)],
                    check=True, capture_output=True, text=True, timeout=8)
            except (OSError, subprocess.SubprocessError) as exc:
                raise RuntimeError('Layout worker enqueue failed') from exc
            state['layout_queued'] = True
            restore._atomic_json(state_file, state)
        return finish()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', action='store_true', required=True)
    p.add_argument('--standby-epoch', required=True, type=int)
    a = p.parse_args(argv)
    try:
        # Fast retry outside both locks. Long active jobs retain the normal
        # systemd safety net; no polling for an unbounded interval.
        deadline = time.monotonic() + 12
        while True:
            result = restore_session_once(epoch=a.standby_epoch)
            if result not in ('deferred', 'lighting'):
                return 0
            if time.monotonic() >= deadline:
                return 75
            time.sleep(0.4 if result == 'deferred' else 0.15)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f'Pre-standby GUI restore refused: {exc}', file=sys.stderr)
        return 75


if __name__ == '__main__':
    sys.exit(main())
