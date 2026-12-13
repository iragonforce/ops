#!/usr/bin/env python3
"""Restore approved windows from one standby epoch, after the GPU lease is free.

Never runs saved commands. Only sends verified Hyprland 0.57 Lua dispatches to
windows that were relaunched by gpu-app-session's allowlisted executor.
"""
from __future__ import annotations
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

SOURCE = Path(__file__).with_name('gpu-app-session.py')
ADDRESS = re.compile(r'0x[0-9a-fA-F]{4,16}\Z')
WORKSPACE = re.compile(r'(?:[0-9]{1,4}|special:[a-zA-Z0-9_.-]{1,80})\Z')
MONITOR = re.compile(r'[a-zA-Z0-9_.-]{1,80}\Z')


def load_session():
    spec = importlib.util.spec_from_file_location('gpu_session_layout_runtime', SOURCE)
    if not spec or not spec.loader:
        raise RuntimeError('GPU session source not present')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def pair(item, *, positive=False):
    if (not isinstance(item, list) or len(item) != 2
            or any(type(x) is not int or abs(x) > 100000 for x in item)
            or (positive and any(x < 1 for x in item))):
        return None
    return item


def expected_layout(entries, attempted):
    """Select only explicitly relaunched allowlisted window types."""
    result = []
    for entry in entries:
        if not isinstance(entry, dict) or entry.get('launcher') not in attempted:
            continue
        windows = entry.get('windows') or []
        if not isinstance(windows, list) or len(windows) > 32:
            raise ValueError('Malformed window list')
        for w in windows:
            if not isinstance(w, dict):
                raise ValueError('Malformed saved window')
            klass = w.get('class')
            name = w.get('workspace_name')
            mon = w.get('monitor_name')
            if (not isinstance(klass, str) or not klass or len(klass) > 256
                    or not isinstance(name, str) or not WORKSPACE.fullmatch(name)
                    or mon is not None and (not isinstance(mon, str) or not MONITOR.fullmatch(mon))
                    or w.get('at') is not None and pair(w['at']) is None
                    or w.get('size') is not None and pair(w['size'], positive=True) is None
                    or type(w.get('fullscreen', 0)) is not int
                    or w.get('fullscreen', 0) not in (0, 1, 2, 3)):
                raise ValueError('Unsafe or unsupported saved window geometry')
            result.append(w)
    if len(result) > 64:
        raise ValueError('Too many restored windows')
    return result


def match_windows(expected, clients):
    """Match only unambiguous windows; Hyprland client enumeration is unordered.

    For one window, exact class count suffices. Multiple windows of one class
    require distinct, already-matched workspaces: positional zip() could swap
    an application's windows, and their new addresses are not old identities.
    """
    groups = {}
    for w in expected:
        groups.setdefault(w['class'].casefold(), []).append(w)
    result = []
    for klass, originals in groups.items():
        current = [w for w in clients if isinstance(w, dict)
                   and isinstance(w.get('class'), str)
                   and w['class'].casefold() == klass
                   and isinstance(w.get('address'), str)
                   and ADDRESS.fullmatch(w['address'])]
        if len(current) != len(originals):
            continue  # Partial startup or ambiguous extras; never guess.
        if len(originals) == 1:
            result.append((originals[0], current[0]))
            continue
        original_names = [w.get('workspace_name') for w in originals]
        if (any(not isinstance(name, str) or not name for name in original_names)
                or len(set(original_names)) != len(original_names)):
            continue  # Same-class windows on one workspace cannot be identified.
        by_workspace = {}
        for client in current:
            workspace = client.get('workspace')
            name = workspace.get('name') if isinstance(workspace, dict) else None
            if not isinstance(name, str) or not name or name in by_workspace:
                by_workspace.clear()
                break
            by_workspace[name] = client
        if set(by_workspace) != set(original_names):
            continue  # Not yet on their original workspaces; avoid guessing.
        result.extend((saved, by_workspace[saved['workspace_name']])
                      for saved in originals)
    return result


def commands(saved, client):
    """Hyprland 0.57 Lua, not removed legacy dispatch syntax."""
    selector = 'address:' + client['address']
    ident = json.dumps(selector)
    ws = json.dumps(saved['workspace_name'])
    ops = []
    if saved.get('monitor_name'):
        ops.append('hl.dsp.window.move({ monitor = '
                   + json.dumps(saved['monitor_name'])
                   + ', follow = false, window = ' + ident + ' })')
    ops.append('hl.dsp.window.move({ workspace = ' + ws
               + ', follow = false, window = ' + ident + ' })')
    floating = saved.get('floating') is True
    ops.append('hl.dsp.window.float({ action = '
               + ('"set"' if floating else '"unset"') + ', window = ' + ident + ' })')
    if floating:
        if pair(saved.get('size'), positive=True):
            w, h = saved['size']
            ops.append(f'hl.dsp.window.resize({{ x = {w}, y = {h}, relative = false, window = {ident} }})')
        if pair(saved.get('at')):
            x, y = saved['at']
            ops.append(f'hl.dsp.window.move({{ x = {x}, y = {y}, relative = false, window = {ident} }})')
    if saved.get('fullscreen') in (1, 2):
        mode = 'fullscreen' if saved['fullscreen'] == 2 else 'maximized'
        ops.append('hl.dsp.window.fullscreen({ mode = ' + json.dumps(mode)
                   + ', action = "set", window = ' + ident + ' })')
    return ['hl.dispatch(' + operation + ')' for operation in ops]


def apply(epoch, *, run_dir: Path, session=None, run=subprocess.run, sleep=time.sleep, rounds=25):
    """Bounded 10-second polling, without keeping the standby lock while sleeping."""
    session = session or load_session()
    restore = session.restore_module()
    done = set()
    for attempt in range(rounds):
        with restore._awake_guard(run_dir):
            if not restore._lease_available():
                return 'deferred'
            manifest = session._read_session(run_dir, restore)
            if manifest['standby_epoch_ns'] != epoch:
                return 'superseded'
            dispatch_path = session._dispatch_file(run_dir, epoch, restore)
            dispatch = restore._read_private_json(dispatch_path)
            if (dispatch.get('standby_epoch_ns') != epoch or
                    dispatch.get('captured_at_ns') != manifest['captured_at_ns'] or
                    dispatch.get('boot_id') != manifest['boot_id'] or
                    dispatch.get('uid') != manifest['uid']):
                raise RuntimeError('Layout dispatch identity mismatch')
            wanted = expected_layout(manifest['entries'], set(dispatch.get('attempted', [])))
            env, clients = restore._desktop_context(run_dir)
            matched = match_windows(wanted, clients)
            for saved, client in matched:
                address = client['address']
                if address in done:
                    continue
                for expression in commands(saved, client):
                    run(['/usr/bin/hyprctl', 'eval', expression], env=env,
                        check=True, capture_output=True, text=True, timeout=5)
                done.add(address)
            if len(done) >= len(wanted):
                return 'done'
        if attempt + 1 < rounds:
            sleep(0.4)
    return 'partial'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--standby-epoch', required=True, type=int)
    args = parser.parse_args(argv)
    try:
        status = apply(args.standby_epoch, run_dir=Path(f'/run/user/{os.getuid()}'))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f'Layout restore refused: {exc}', file=sys.stderr)
        return 1
    print('Layout restore: ' + status)
    return 0 if status in ('done', 'superseded') else 1


if __name__ == '__main__':
    raise SystemExit(main())
