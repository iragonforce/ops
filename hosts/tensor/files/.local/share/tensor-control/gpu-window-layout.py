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
                   and w.get('mapped', True) and not w.get('hidden')
                   and isinstance(w.get('class'), str)
                   and w['class'].casefold() == klass
                   and isinstance(w.get('address'), str)
                   and ADDRESS.fullmatch(w['address'])]
        if len(current) != len(originals):
            continue  # Partial startup or ambiguous extras; never guess.
        if len(originals) == 1:
            if klass == 'steam' and originals[0].get('steam_main') and current[0].get('title') != 'Steam':
                continue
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


def commands(saved, client, connectors=None):
    """Hyprland 0.57 Lua, not removed legacy dispatch syntax."""
    selector = 'address:' + client['address']
    ident = json.dumps(selector)
    ws = json.dumps(saved['workspace_name'])
    ops = []
    if client.get('fullscreen') or client.get('fullscreenClient'):
        ops.append('hl.dsp.window.fullscreen_state({ internal = 0, client = 0, '
                   + 'action = "set", window = ' + ident + ' })')
    # Moving to the current monitor is NOT a no-op: it sends the client to
    # that monitor's active workspace, potentially destroying its old one.
    change_monitor = (saved.get('monitor_name') and
                      (connectors or {}).get(client.get('monitor')) != saved['monitor_name'])
    if change_monitor:
        ops.append('hl.dsp.window.move({ monitor = '
                   + json.dumps(saved['monitor_name'])
                   + ', follow = false, window = ' + ident + ' })')
    if change_monitor or (client.get('workspace') or {}).get('name') != saved['workspace_name']:
        ops.append('hl.dsp.window.move({ workspace = ' + ws
                   + ', follow = false, window = ' + ident + ' })')
    floating = saved.get('floating') is True
    ops.append('hl.dsp.window.float({ action = '
               + ('"enable"' if floating else '"disable"') + ', window = ' + ident + ' })')
    if floating:
        if pair(saved.get('size'), positive=True):
            w, h = saved['size']
            ops.append(f'hl.dsp.window.resize({{ x = {w}, y = {h}, relative = false, window = {ident} }})')
        if pair(saved.get('at')):
            x, y = saved['at']
            ops.append(f'hl.dsp.window.move({{ x = {x}, y = {y}, relative = false, window = {ident} }})')
    mode = saved.get('fullscreen', 0)
    client_mode = saved.get('fullscreen_client')
    if type(client_mode) is not int or client_mode not in (0, 1, 2, 3):
        client_mode = mode
    if mode or client_mode:
        ops.append(f'hl.dsp.window.fullscreen_state({{ internal = {mode}, client = {client_mode}, '
                   f'action = "set", window = {ident} }})')
    return ['hl.dispatch(' + operation + ')' for operation in ops]


def placed(saved, client, connectors):
    """Check compositor state, never treat an eval exit code as placement."""
    if saved.get('monitor_name') and connectors.get(client.get('monitor')) != saved['monitor_name']:
        return False
    if (client.get('workspace') or {}).get('name') != saved['workspace_name']:
        return False
    if (client.get('floating') is not bool(saved.get('floating'))
            or client.get('fullscreen') != saved.get('fullscreen', 0)):
        return False
    if saved.get('fullscreen_client') is not None and client.get('fullscreenClient') != saved['fullscreen_client']:
        return False
    # The compositor owns the coordinates of tiles and maximized windows.
    return (not saved.get('floating') or bool(saved.get('fullscreen'))
            or all(saved.get(k) is None or saved[k] == client.get(k) for k in ('at', 'size')))


def apply(epoch, *, run_dir: Path, session=None, run=subprocess.run, sleep=time.sleep, rounds=50):
    """Fast first polls, then back off. Never sleep while holding the seat lock."""
    session = session or load_session()
    restore = session.restore_module()
    done, sent = set(), {}
    # Steam can replace its first XWayland surface. Do not latch a match
    # through a display disconnect, a new window address or a DPMS-off poll.
    steam_sample = None
    steam_since = None
    for attempt in range(rounds):
        with restore._awake_guard(run_dir, ready_epoch=epoch):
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
            accepted = dispatch.get('accepted', [])
            if not isinstance(accepted, list) or any(not isinstance(k, str) or
                    k not in dispatch.get('attempted', []) for k in accepted):
                raise RuntimeError('Unverified layout request')
            wanted = expected_layout(manifest['entries'], set(accepted))
            if not wanted:
                return 'done'
            env, clients = restore._desktop_context(run_dir)
            matched = match_windows(wanted, clients)
            connectors = {}
            if any(saved.get('monitor_name') for saved in wanted):
                response = run(['/usr/bin/hyprctl', '-j', 'monitors'], env=env,
                               check=True, capture_output=True, text=True, timeout=3)
                connectors = {m['id']: m['name'] for m in json.loads(response.stdout)
                              if not m.get('disabled') and m.get('dpmsStatus', True)
                              and m.get('name') != 'FALLBACK'}
            steam = [(s, c) for s, c in matched if s['class'].casefold() == 'steam']
            if steam:
                sample = (sorted(connectors.items()), sorted(c['address'] for _, c in steam))
                if sample != steam_sample:
                    steam_sample, steam_since = sample, None
            else:
                steam_sample, steam_since = None, None
            steam_ok = bool(steam)
            for saved, client in matched:
                address = client['address']
                key = (saved['class'].casefold(), saved['workspace_name'])
                is_steam = key[0] == 'steam'
                if not is_steam and key in done:
                    continue
                if (saved.get('monitor_name') and saved['monitor_name'] not in connectors.values()):
                    if is_steam:
                        steam_ok = False
                    continue  # connector still negotiating DPMS; do not guess
                if placed(saved, client, connectors):
                    if not is_steam:
                        done.add(key)
                    continue
                if is_steam:
                    steam_ok = False
                    # Do not exhaust retries on a temporary connector or while
                    # the controller is still negotiating lighting and DPMS.
                    if (run_dir / 'tensor-visual-standby.json').exists():
                        continue
                if saved['class'].lower() == 'org.kde.dolphin' and 'parked_address' in dispatch:
                    if (address != dispatch['parked_address'] or
                            (client.get('workspace') or {}).get('name') != 'special:dolphin-warm'):
                        continue
                if address in sent and attempt - sent[address][0] < 4:
                    continue
                count = sent.get(address, (0, 0))[1]
                if count >= 3:
                    continue  # do not keep fighting subsequent user moves
                sent[address] = (attempt, count + 1)
                ops = commands(saved, client, connectors)
                # Hyprland can keep a dynamic workspace on the wrong monitor
                # after link renegotiation. Moving the window alone then loops
                # back. Only rehome an isolated displaced workspace, never peers.
                ws, mon = saved['workspace_name'], saved.get('monitor_name')
                if (is_steam and mon and ws.isdecimal() and int(ws) > 18
                        and (client.get('workspace') or {}).get('name') == ws
                        and connectors.get(client.get('monitor')) not in (None, mon)
                        and not any(c.get('address') != address and
                                    (c.get('workspace') or {}).get('name') == ws for c in clients)):
                    ops = ['hl.dispatch(hl.dsp.workspace.move({ workspace = '
                           + json.dumps(ws) + ', monitor = ' + json.dumps(mon) + ' }))']
                for expression in ops:
                    result = run(['/usr/bin/hyprctl', 'eval', expression], env=env,
                                 check=True, capture_output=True, text=True, timeout=5)
                    if result.stdout.strip() != 'ok':
                        break
            if not steam_ok or (run_dir / 'tensor-visual-standby.json').exists():
                steam_since = None
            elif steam_since is None:
                steam_since = time.monotonic()
            # Verify across the monitor daemon's two-second profile debounce.
            stable = len(steam) if steam_since is not None and time.monotonic() - steam_since >= 3 else 0
            if len(done) + stable == len(wanted):
                return 'done'
        if attempt + 1 < rounds:
            sleep(0.1 if attempt < 10 else 0.5)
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
