"""Regression tests for the host-scheduled CraftControl backup bridge."""

from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import fcntl


SOURCE = (
    Path(__file__).resolve().parents[1]
    / "hosts/nexus/files/usr/local/libexec/craftcontrol-scheduled-backup.py"
)
spec = importlib.util.spec_from_file_location("scheduled_backup", SOURCE)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)

    def add(self, name, days_ago, *, invalid=False):
        directory = self.root / name
        directory.mkdir()
        if not invalid:
            (directory / "manifest.json").write_text(
                json.dumps({
                    "id": name,
                    "created_at": (self.now - timedelta(days=days_ago)).isoformat(),
                })
            )
        return directory

    def test_seven_days_protects_newest_and_recovery_directory(self):
        old = self.add("20261120T120000.000000Z", 14)
        middle = self.add("20261128T120000.000000Z", 6)
        newest = self.add("20261203T120000.000000Z", 1)
        recovery = self.add("pre-restore", 30)
        invalid = self.add("20261119T120000.000000Z", 15, invalid=True)
        removed = module.prune_age(self.root, self.now, days=7)
        self.assertEqual(removed, [old.name])
        for path in (middle, newest, recovery, invalid):
            self.assertTrue(path.exists())

    def test_last_valid_set_survives_even_when_old(self):
        only = self.add("20261101T120000.000000Z", 33)
        self.assertEqual(module.prune_age(self.root, self.now, days=7), [])
        self.assertTrue(only.exists())

    def test_invalid_clock_and_directory_are_not_pruned(self):
        future = self.add("20261205T120000.000000Z", -1)
        bad = self.add("20261101T120000.000000Z", 33)
        (bad / "manifest.json").write_text('{"created_at": "bad"}')
        self.assertEqual(module.prune_age(self.root, self.now, days=7), [])
        self.assertTrue(future.exists() and bad.exists())

    def test_symlink_is_not_followed(self):
        with tempfile.TemporaryDirectory() as elsewhere:
            destination = Path(elsewhere) / "keep"
            destination.mkdir()
            (self.root / "20261101T120000.000000Z").symlink_to(destination)
            self.add("20261203T120000.000000Z", 1)
            self.assertEqual(module.prune_age(self.root, self.now, days=7), [])
            self.assertTrue(destination.exists())


class HostWrapperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.wrapper = SOURCE.parents[1] / "sbin/craftcontrol-backup"
        self.docker = self.root / "fake-docker"
        self.marker = self.root / "called"
        self.docker.write_text(
            "#!/bin/sh\n"
            "printf '%s\\n' called >> \"$MARKER\"\n"
            "if [ \"$FAKE_FAILURE\" = 1 ]; then exit 25; fi\n"
            "printf '%s\\n' '{\"ok\":true,\"id\":\"private\",\"expired_removed\":2}'\n"
        )
        self.docker.chmod(0o700)
        self.env = {
            **os.environ,
            "DOCKER_BIN": str(self.docker),
            "BACKUP_SOURCE": str(SOURCE),
            "LOCK_FILE": str(self.root / "lock"),
            "MARKER": str(self.marker),
            "FAKE_FAILURE": "0",
        }

    def run_wrapper(self, **overrides):
        return subprocess.run(
            ["bash", str(self.wrapper)],
            env={**self.env, **overrides},
            capture_output=True,
            text=True,
            check=False,
        )

    def test_success_suppresses_backup_identifier(self):
        result = self.run_wrapper()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("expired sets removed: 2", result.stdout)
        self.assertNotIn("private", result.stdout)
        self.assertTrue(self.marker.is_file())

    def test_failure_is_nonzero_and_never_reports_success(self):
        result = self.run_wrapper(FAKE_FAILURE="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("verified", result.stdout)

    def test_lock_skips_concurrent_run(self):
        lock = self.root / "lock"
        with lock.open("w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = self.run_wrapper()
        self.assertEqual(result.returncode, 0)
        self.assertIn("already running", result.stdout)
        self.assertFalse(self.marker.exists())


if __name__ == "__main__":
    unittest.main()
