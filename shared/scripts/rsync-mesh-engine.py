#!/usr/bin/env python3
"""Three-host rsync mesh with replicated deletion/recreation events.

Nexus and Tensor coordinate direct links; Qubit only needs SSH and rsync.
"""
import argparse
import json
import os
import pathlib
import shlex
import socket
import subprocess
import sys
import tempfile
import uuid

HOSTS = {
    "nexus": ("/home/iragonforce/rsync", None),
    "tensor": ("/home/iragonforce/rsync", "192.168.1.3"),
    "qubit": ("/Users/iragonforce/rsync", "100.103.67.56"),
}
EDGES = {"nexus": ("tensor", "qubit"), "tensor": ("qubit",)}
HIDDEN = frozenset((".rsync-mesh-conflicts", ".rsync-mesh-events"))


class MeshError(Exception):
    pass


def valid_path(p):
    if not isinstance(p, str) or not p or p.startswith("/") or "\x00" in p:
        return False
    parts = p.split("/")
    if any(x in ("", ".", "..") for x in parts):
        return False
    if any(part in HIDDEN for part in parts):
        return False
    if parts[-1] == ".DS_Store" or parts[-1].startswith("._"):
        return False
    return True


def scan_local(root):
    found = set()
    for base, dirs, files in os.walk(root, followlinks=False):
        relative = os.path.relpath(base, root)
        if relative == ".":
            relative = ""
        dirs[:] = [d for d in dirs if d not in HIDDEN and d != ".DS_Store" and not d.startswith("._")]
        for entry in dirs + files:
            name = (relative + "/" if relative else "") + entry
            if valid_path(name):
                found.add(name)
    return found


def scan_output(data):
    result = set()
    for raw in data.split(b"\x00"):
        if not raw:
            continue
        text = os.fsdecode(raw)
        if not text.startswith("./"):
            raise MeshError("Unexpected find output outside root")
        path = text[2:]
        if valid_path(path):
            result.add(path)
    return result


def event_version(event):
    if event is None:
        return ""
    return event["id"]


def parent_paths(path):
    parts = path.split("/")
    return ["/".join(parts[:i]) for i in range(1, len(parts))]


def effective_event(path, events):
    values = [events[p] for p in parent_paths(path) + [path] if p in events]
    return max(values, key=lambda v: (v["clock"], v["host"], v["id"])) if values else None


def current_events(directory):
    newest = {}
    max_clock = 0
    for file in directory.glob("*.json"):
        try:
            if file.is_symlink() or not file.is_file():
                raise ValueError("event must be a regular file")
            e = json.loads(file.read_text(encoding="utf-8"))
            if e["version"] != 1 or e["kind"] not in ("delete", "revive") or not valid_path(e["path"]):
                raise ValueError("invalid event")
            if not isinstance(e["clock"], int) or e["clock"] <= 0 or e["host"] not in HOSTS:
                raise ValueError("invalid clock or host")
            if not isinstance(e["id"], str) or not e["id"].endswith(".json") or file.name != e["id"]:
                raise ValueError("event ID mismatch")
            max_clock = max(max_clock, e["clock"])
            prev = newest.get(e["path"])
            if not prev or (e["clock"], e["host"], e["id"]) > (prev["clock"], prev["host"], prev["id"]):
                newest[e["path"]] = e
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise MeshError(f"Invalid deletion event {file}: {exc}") from exc
    return newest, max_clock


def proposed_changes(before, now, events):
    """Compare the same host at the same event generation."""
    if not before:
        return [], []
    previous = set(before["paths"])
    prev_events = before["events"]
    gone, revived = [], []
    for p in sorted(previous - now, key=lambda x: (x.count("/"), x)):
        if any(p == parent or p.startswith(parent + "/") for parent in gone):
            continue
        current = effective_event(p, events)
        if prev_events.get(p, "") != event_version(current):
            continue
        if current is None or current["kind"] != "delete":
            gone.append(p)
    for p in sorted(now - previous, key=lambda x: (x.count("/"), x)):
        if any(p == parent or p.startswith(parent + "/") for parent in revived):
            continue
        current = effective_event(p, events)
        if current and current["kind"] == "delete" and prev_events.get(p, "") == current["id"]:
            revived.append(p)
    return gone, revived


def active_deletions(events):
    result = []
    for p in sorted(events, key=lambda x: (x.count("/"), x)):
        event = effective_event(p, events)
        if event is None or event["kind"] != "delete":
            continue
        if any(p == parent or p.startswith(parent + "/") for parent in result):
            continue
        if event["path"] != p:
            continue
        result.append(p)
    return result


def shell(q):
    return shlex.quote(str(q))


def ssh_args(peer):
    address = HOSTS[peer][1]
    if not address:
        raise MeshError(f"No network address for {peer}")
    return ["ssh", "-o", f"HostName={address}", "-o", "ProxyCommand=none",
            "-o", "ProxyJump=none", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "ConnectTimeout=5", "-o", "ConnectionAttempts=1",
            "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=2", f"iragonforce@{peer}"]


def rsync_remote_shell(peer):
    return " ".join(shell(x) for x in ssh_args(peer)[:-1])


def run(cmd, *, check=True, capture=False):
    result = subprocess.run(cmd, check=False, stdout=subprocess.PIPE if capture else None,
                            stderr=subprocess.PIPE if capture else None)
    if check and result.returncode:
        stderr = (result.stderr or b"").decode("utf-8", errors="replace")
        raise MeshError(f"command failed ({result.returncode}): {cmd[0]} {stderr[:350]}")
    return result


def route_ok(host, peer):
    address = HOSTS[peer][1]
    p = run(["ip", "-4", "route", "get", address], check=False, capture=True)
    if p.returncode:
        return False
    tokens = p.stdout.decode(errors="replace").split()
    if peer == "tensor":
        return (host == "nexus" and "src" in tokens and
                tokens[tokens.index("src") + 1] == "192.168.1.2" and
                "via" not in tokens and "tailscale0" not in tokens)
    return "dev" in tokens and tokens[tokens.index("dev") + 1] == "tailscale0"


def remote_shell(peer, script, *, capture=False, check=True):
    return run(ssh_args(peer) + [script], check=check, capture=capture)


def scan_remote(peer):
    folder = shell(HOSTS[peer][0])
    script = (f"cd {folder} && find . -mindepth 1 \\( -name .rsync-mesh-conflicts -o -name .rsync-mesh-events \\) -prune -o "
              "\\( -type d -o -type f -o -type l \\) -print0")
    return scan_output(remote_shell(peer, script, capture=True).stdout)


def preflight(peer):
    root = shell(HOSTS[peer][0])
    script = f"test -d {root} && test -w {root} && command -v rsync >/dev/null && command -v find >/dev/null"
    if remote_shell(peer, script, check=False, capture=True).returncode != 0:
        return False
    journal = shell(f"{HOSTS[peer][0]}/.rsync-mesh-events")
    return remote_shell(peer, f"mkdir -p {journal}", check=False, capture=True).returncode == 0


def metadata_rsync(root, peer, direction, dry):
    events_dir = root / ".rsync-mesh-events"
    remote = f"iragonforce@{peer}:{HOSTS[peer][0]}/.rsync-mesh-events/"
    local = f"{events_dir}/"
    options = ["rsync", "-rlt", "--ignore-existing", "--include=*.json", "--exclude=*",
               "--timeout=90", "-e", rsync_remote_shell(peer)]
    if dry:
        options.append("--dry-run")
    src, dst = (remote, local) if direction == "pull" else (local, remote)
    return run(options + [src, dst], check=False).returncode == 0


def new_event(events_dir, clock, host, kind, path):
    event_id = f"{clock:019d}-{host}-{uuid.uuid4().hex}.json"
    e = {"version": 1, "id": event_id, "clock": clock, "host": host, "kind": kind, "path": path}
    raw = json.dumps(e, ensure_ascii=True, separators=(",", ":")).encode()
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=events_dir)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, events_dir / event_id)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return e


def archive_local(root, path, event_id, dry):
    if not valid_path(path):
        raise MeshError("Unsafe local deletion path")
    source = root / path
    if not os.path.lexists(source):
        return
    dest = root / ".rsync-mesh-conflicts" / "deleted" / event_id.removesuffix(".json") / path
    print(f"{'WOULD ARCHIVE' if dry else 'ARCHIVE'} local {path}", flush=True)
    if not dry:
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.rename(source, dest)


def archive_remote(peer, path, event_id, dry):
    if not valid_path(path):
        raise MeshError("Unsafe remote deletion path")
    root = HOSTS[peer][0]
    source = f"./{path}"
    destination = f"./.rsync-mesh-conflicts/deleted/{event_id.removesuffix('.json')}/{path}"
    parent = str(pathlib.PurePosixPath(destination).parent)
    script = (f"cd {shell(root)} && "
              f"if [ -e {shell(source)} ] || [ -L {shell(source)} ]; then "
              f"mkdir -p {shell(parent)} && mv {shell(source)} {shell(destination)}; fi")
    print(f"{'WOULD ARCHIVE' if dry else 'ARCHIVE'} {peer} {path}", flush=True)
    if not dry:
        remote_shell(peer, script)


def copy_data(root, peer, direction, dry):
    local = f"{root}/"
    remote = f"iragonforce@{peer}:{HOSTS[peer][0]}/"
    src, dst = (remote, local) if direction == "pull" else (local, remote)
    opts = ["rsync", "-rltp", "--update", "--backup", "--backup-dir=.rsync-mesh-conflicts",
            "--exclude=/.rsync-mesh-conflicts/", "--exclude=/.rsync-mesh-events/",
            "--exclude=.DS_Store", "--exclude=._*", "--itemize-changes",
            "--timeout=90", "-e", rsync_remote_shell(peer)]
    if dry:
        opts.append("--dry-run")
    return run(opts + [src, dst], check=False).returncode == 0


def load_snapshot(state, peer):
    file = state / f"observation-{peer}.json"
    if not file.exists():
        return None
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
        if data["version"] != 1 or not isinstance(data["paths"], list) or not isinstance(data["events"], dict):
            raise ValueError("incorrect schema")
        if not all(valid_path(p) for p in data["paths"]):
            raise ValueError("unsafe path")
        return data
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise MeshError(f"Snapshot corruption: {file}: {exc}") from exc


def save_snapshot(state, peer, names, events):
    tracked = names | set(events.keys())
    payload = {"version": 1, "paths": sorted(names),
               "events": {p: event_version(effective_event(p, events)) for p in sorted(tracked)
                          if effective_event(p, events)}}
    fd, tmp = tempfile.mkstemp(prefix=".snapshot-", dir=state)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, state / f"observation-{peer}.json")
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    host = socket.gethostname().split(".")[0]
    if os.getuid() == 0 or os.environ.get("USER") != "iragonforce" or host not in EDGES:
        raise MeshError("Run only as iragonforce on nexus or tensor")
    root = pathlib.Path.home() / "rsync"
    state = pathlib.Path.home() / ".local/state/rsync-mesh"
    events_dir = root / ".rsync-mesh-events"
    root.mkdir(parents=True, exist_ok=True)
    events_dir.mkdir(exist_ok=True)
    (root / ".rsync-mesh-conflicts").mkdir(exist_ok=True)
    if not root.is_dir():
        raise MeshError(f"Missing root: {root}")

    import fcntl
    state.mkdir(parents=True, exist_ok=True)
    lock_path = state / "lock"
    with open(lock_path, "a+") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        peers = []
        for peer in EDGES[host]:
            if not route_ok(host, peer):
                print(f"SKIP {peer}: required LAN/Tailscale route unavailable", file=sys.stderr)
            elif not preflight(peer):
                print(f"SKIP {peer}: SSH, folder or remote rsync unavailable", file=sys.stderr)
            else:
                peers.append(peer)

        ready = []
        for peer in peers:
            if metadata_rsync(root, peer, "pull", args.dry_run):
                ready.append(peer)
            else:
                print(f"SKIP {peer}: could not retrieve deletion journal", file=sys.stderr)
        peers = ready
        events, clock = current_events(events_dir)
        inventory = {host: scan_local(root)}
        for peer in peers[:]:
            try:
                inventory[peer] = scan_remote(peer)
            except MeshError as e:
                peers.remove(peer)
                print(f"SKIP {peer}: inventory failed: {e}", file=sys.stderr)

        pending = []
        for node, paths in inventory.items():
            prior = load_snapshot(state, node)
            deleted, revived = proposed_changes(prior, paths, events)
            pending.extend(("delete", path, node) for path in deleted)
            pending.extend(("revive", path, node) for path in revived)

        for kind, path, node in pending:
            print(f"{'WOULD RECORD' if args.dry_run else 'RECORD'} {kind} {path} (observed on {node})", flush=True)
            if not args.dry_run:
                clock += 1
                new_event(events_dir, clock, host, kind, path)
        if not args.dry_run:
            events, clock = current_events(events_dir)

        ready = []
        for peer in peers:
            if metadata_rsync(root, peer, "push", args.dry_run):
                ready.append(peer)
            else:
                print(f"SKIP {peer}: could not deliver deletion journal", file=sys.stderr)
        peers = ready

        deleted_paths = active_deletions(events)
        try:
            for path in deleted_paths:
                event = effective_event(path, events)
                archive_local(root, path, event["id"], args.dry_run)
        except (OSError, MeshError) as e:
            raise MeshError(f"Local archival failed; refusing data sync: {e}") from e
        ready = []
        for peer in peers:
            try:
                for path in deleted_paths:
                    archive_remote(peer, path, effective_event(path, events)["id"], args.dry_run)
                ready.append(peer)
            except MeshError as e:
                print(f"SKIP {peer}: remote archival failed: {e}", file=sys.stderr)
        peers = ready

        successful = []
        for peer in peers:
            print(f"PULL {peer}", flush=True)
            if copy_data(root, peer, "pull", args.dry_run):
                successful.append(peer)
            else:
                print(f"ERROR {peer}: pull failed, push disabled", file=sys.stderr)
        fully_synced = []
        for peer in successful:
            print(f"PUSH {peer}", flush=True)
            if copy_data(root, peer, "push", args.dry_run):
                fully_synced.append(peer)
            else:
                print(f"ERROR {peer}: push failed, no snapshot update", file=sys.stderr)
        successful = fully_synced

        if not args.dry_run:
            for path in deleted_paths:
                archive_local(root, path, effective_event(path, events)["id"], False)
            for peer in successful[:]:
                try:
                    for path in deleted_paths:
                        archive_remote(peer, path, effective_event(path, events)["id"], False)
                except MeshError:
                    successful.remove(peer)
                    print(f"SKIP {peer}: post-sync archival failed", file=sys.stderr)
            save_snapshot(state, host, scan_local(root), events)
            for peer in successful:
                try:
                    save_snapshot(state, peer, scan_remote(peer), events)
                except MeshError:
                    print(f"WARN {peer}: post-sync inventory failed; snapshot unchanged", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except MeshError as error:
        print(f"rsync-mesh: {error}", file=sys.stderr)
        sys.exit(1)
