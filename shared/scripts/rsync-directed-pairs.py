#!/usr/bin/env python3
"""Directed, pairwise rsync. Each pair owns its own data, events and snapshots.

Nexus coordinates nexus<->tensor and nexus<->qubit.
Qubit coordinates qubit<->tensor so that pair works without Nexus.
No peer pair is coordinated by two running hosts.
"""
import argparse
import fcntl
import importlib.util
import os
from pathlib import Path
import re
import socket
import subprocess
import sys

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("rsync_mesh_core", HERE / "rsync-mesh-engine.py")
core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core)

HOSTS = ("nexus", "tensor", "qubit")
COORDINATORS = {"nexus": ("tensor", "qubit"), "qubit": ("tensor",)}
HOME_ROOT = {
    "nexus": "/home/iragonforce/rsync",
    "tensor": "/home/iragonforce/rsync",
    "qubit": "/Users/iragonforce/rsync",
}
TAILSCALE = {
    "nexus": "100.96.255.81",
    "tensor": "100.114.178.50",
    "qubit": "100.103.67.56",
}
LAN = {
    "nexus": ("192.168.1.2",),
    "tensor": ("192.168.1.3",),
    "qubit": ("192.168.1.4", "192.168.1.5"),
}


def candidate_addresses(peer):
    if peer not in HOSTS:
        raise ValueError(f"Unknown peer: {peer}")
    return [(address, "LAN") for address in LAN[peer]] + [(TAILSCALE[peer], "Tailscale")]


def check_lan_route(address):
    """Reject LAN candidates routed through Tailscale or subnet routers."""
    if sys.platform == "darwin":
        result = subprocess.run(["route", "-n", "get", address], capture_output=True, text=True)
        if result.returncode:
            return False
        match = re.search(r"^\s*interface:\s*(\S+)", result.stdout, re.M)
        return bool(match and not match.group(1).startswith(("utun", "tun", "tailscale")))
    result = subprocess.run(["ip", "-4", "route", "get", address], capture_output=True, text=True)
    if result.returncode:
        return False
    tokens = result.stdout.split()
    return "dev" in tokens and tokens[tokens.index("dev") + 1] != "tailscale0" and "via" not in tokens


def ssh_command(peer, address):
    return [
        "ssh", "-o", f"HostName={address}",
        "-o", "ProxyCommand=none", "-o", "ProxyJump=none",
        "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
        "-o", "ConnectTimeout=2", "-o", "ConnectionAttempts=1",
        "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=2",
        f"iragonforce@{peer}",
    ]


def pick_address(peer, *, exclude=()):
    """SSH success is necessary: never infer a usable link from ping alone."""
    for address, channel in candidate_addresses(peer):
        if address in exclude:
            continue
        if channel == "LAN" and not check_lan_route(address):
            continue
        attempt = subprocess.run(ssh_command(peer, address) + ["true"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if attempt.returncode == 0:
            return address, channel
    return None


def ensure_directories(root):
    root.mkdir(parents=True, exist_ok=True)
    for host in HOSTS:
        target = root / host
        if target.is_symlink():
            raise core.MeshError(f"Refusing symlinked host directory: {target}")
        target.mkdir(exist_ok=True)
    return root


def local_pair_root(root, peer):
    return root / peer


def remote_pair_root(host, peer):
    return HOME_ROOT[peer] + "/" + host


def pair_state(root, host, peer):
    return Path.home() / ".local/state/rsync-directed-v2" / "-".join(sorted((host, peer)))


def preflight_remote(peer, remote_dir, *, dry_run):
    command = (f"test ! -L {core.shell(remote_dir)} && "
               f"test -d {core.shell(remote_dir)} && "
               f"test -w {core.shell(remote_dir)} && "
               f"command -v rsync >/dev/null && command -v find >/dev/null")
    if dry_run:
        return core.remote_shell(peer, command, check=False, capture=True).returncode == 0
    # Never alter another pair's data. Reserve only hidden metadata for this pair.
    ensure = (f"mkdir -p {core.shell(remote_dir)} "
              f"{core.shell(remote_dir + '/.rsync-mesh-events')} "
              f"{core.shell(remote_dir + '/.rsync-mesh-conflicts')} && {command}")
    return core.remote_shell(peer, ensure, check=False, capture=True).returncode == 0


def sync_pair(root, host, peer, *, dry_run=False):
    """One coordinator owns this pair; no third host receives pair contents."""
    directory = local_pair_root(root, peer)
    state = pair_state(root, host, peer)
    state.mkdir(parents=True, exist_ok=True)
    with (state / "lock").open("a+") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(f"SKIP {peer}: pair already running", flush=True)
            return True

        events_dir = directory / ".rsync-mesh-events"
        archive = directory / ".rsync-mesh-conflicts"
        if not dry_run:
            events_dir.mkdir(exist_ok=True)
            archive.mkdir(exist_ok=True)
        if not events_dir.is_dir():
            print(f"SKIP {peer}: journal directory missing (dry-run)", flush=True)
            return False

        remote_dir = remote_pair_root(host, peer)
        exhausted = set()
        for _ in candidate_addresses(peer):
            selection = pick_address(peer, exclude=exhausted)
            if not selection:
                break
            address, channel = selection
            exhausted.add(address)
            core.HOSTS[peer] = (remote_dir, address)
            print(f"PAIR {host}<->{peer} via {address} [{channel}]", flush=True)
            try:
                if not preflight_remote(peer, remote_dir, dry_run=dry_run):
                    continue
                if not core.metadata_rsync(directory, peer, "pull", dry_run):
                    continue
                events, clock = core.current_events(events_dir)
                local_now = core.scan_local(directory)
                remote_now = core.scan_remote(peer)

                changes = []
                for node, now in (("local", local_now), ("remote", remote_now)):
                    previous = core.load_snapshot(state, node)
                    gone, revived = core.proposed_changes(previous, now, events)
                    changes.extend((kind, path, node) for kind, paths in
                                   (("delete", gone), ("revive", revived)) for path in paths)

                for kind, path, node in changes:
                    print(f"{'WOULD RECORD' if dry_run else 'RECORD'} {kind} {path} on {node}", flush=True)
                    if not dry_run:
                        clock += 1
                        core.new_event(events_dir, clock, host, kind, path)
                if not dry_run:
                    events, clock = core.current_events(events_dir)

                if not core.metadata_rsync(directory, peer, "push", dry_run):
                    continue
                active = core.active_deletions(events)
                for path in active:
                    record = core.effective_event(path, events)
                    core.archive_local(directory, path, record["id"], dry_run)
                    core.archive_remote(peer, path, record["id"], dry_run)
                if not core.copy_data(directory, peer, "pull", dry_run):
                    continue
                if not core.copy_data(directory, peer, "push", dry_run):
                    continue
                for path in active:
                    record = core.effective_event(path, events)
                    core.archive_local(directory, path, record["id"], dry_run)
                    core.archive_remote(peer, path, record["id"], dry_run)
                if not dry_run:
                    # Only advance both observations after the full pair sync.
                    core.save_snapshot(state, "local", core.scan_local(directory), events)
                    core.save_snapshot(state, "remote", core.scan_remote(peer), events)
                print(f"PASS {host}<->{peer}", flush=True)
                return True
            except (OSError, core.MeshError) as exc:
                print(f"RETRY {peer} after {address}: {exc}", file=sys.stderr)
        print(f"UNAVAILABLE {host}<->{peer}: LAN and Tailscale candidates exhausted",
              file=sys.stderr)
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--host", choices=tuple(COORDINATORS), default=None)
    args = parser.parse_args()
    host = args.host or socket.gethostname().split(".")[0]
    if host not in COORDINATORS or os.getuid() == 0 or os.environ.get("USER") != "iragonforce":
        raise core.MeshError("Must run as iragonforce on a supported coordinator")
    root = ensure_directories(Path.home() / "rsync")
    results = [sync_pair(root, host, peer, dry_run=args.dry_run) for peer in COORDINATORS[host]]
    if not all(results):
        raise core.MeshError("One or more pairs could not synchronize (will retry next cycle)")


if __name__ == "__main__":
    try:
        main()
    except core.MeshError as exc:
        print(f"rsync-directed: {exc}", file=sys.stderr)
        sys.exit(1)
