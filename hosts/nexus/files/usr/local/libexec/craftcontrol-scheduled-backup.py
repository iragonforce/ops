"""Create CraftControl-format Bedrock backups through the installed send-command.

The deployed Bedrock container has OpenStdin=false, so CraftControl's normal
attach_socket console cannot hold saves. This bridge uses the same BackupService
and its verified manifests without changing either production container image.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import shutil
import time

BACKUP_ID = re.compile(r"\d{8}T\d{6}\.\d{6}Z\Z")
ALLOWED_COMMANDS = {("save", "hold"), ("save", "query"), ("save", "resume")}


def prune_age(root: Path, now: datetime, *, days: int = 7) -> list[str]:
    """Remove only valid, expired sets; always retain the newest valid set."""
    if days < 1 or now.tzinfo is None:
        raise ValueError("days must be positive and now must include a timezone")
    if not root.is_dir() or root.is_symlink():
        raise ValueError("backup root must be an existing real directory")
    root = root.resolve()
    sets: list[tuple[datetime, Path]] = []
    for path in root.iterdir():
        if path.is_symlink() or not path.is_dir() or not BACKUP_ID.fullmatch(path.name):
            continue
        manifest = path / "manifest.json"
        if manifest.is_symlink() or not manifest.is_file():
            continue
        try:
            data = json.loads(manifest.read_text())
            created = datetime.fromisoformat(data["created_at"])
        except (OSError, ValueError, TypeError, KeyError):
            continue
        if data.get("id") != path.name or created.tzinfo is None:
            continue
        sets.append((created.astimezone(timezone.utc), path))
    if not sets:
        return []
    sets.sort(key=lambda entry: (entry[0], entry[1].name), reverse=True)
    newest = sets[0][1]
    cutoff = now.astimezone(timezone.utc) - timedelta(days=days)
    removed = []
    for created, path in sets[1:]:
        if created >= cutoff or path == newest:
            continue
        if path.is_symlink() or path.resolve().parent != root:
            raise RuntimeError("backup set escaped its root")
        shutil.rmtree(path)
        removed.append(path.name)
    return removed


class SendCommandConsole:
    """Minimal allowlisted adapter for BackupService's console protocol."""

    def __init__(self, container_name: str):
        self.container_name = container_name

    def _send(self, parts: list[str]) -> str:
        import docker

        if tuple(parts) not in ALLOWED_COMMANDS:
            raise ValueError("unsupported backup command")
        client = docker.from_env()
        try:
            container = client.containers.get(self.container_name)
            since = int(time.time()) - 1
            result = container.exec_run(["send-command", *parts])
            if result.exit_code != 0:
                raise RuntimeError("Bedrock send-command failed")
            time.sleep(1)
            return container.logs(since=since, tail=70).decode("utf-8", "replace")
        finally:
            client.close()

    def send(self, parts: list[str]) -> None:
        self._send(parts)

    def send_and_read(self, parts: list[str]) -> str:
        return self._send(parts)


def main() -> None:
    from src.core.config import Settings
    from src.operations.backup import BackupService, docker_container_running

    settings = Settings.from_env()
    service = BackupService(
        settings.database,
        settings.project,
        settings.backup_root,
        SendCommandConsole(settings.container),
        lambda: docker_container_running(settings.container),
    )
    result = service.create()  # verifies the set; always resumes Bedrock saves
    if result.get("ok") is not True:
        raise RuntimeError("coordinated backup failed verification")
    removed = prune_age(service.backup_root, datetime.now(timezone.utc), days=7)
    print(json.dumps({"ok": True, "id": result["id"], "expired_removed": len(removed)}))


if __name__ == "__main__":
    main()
