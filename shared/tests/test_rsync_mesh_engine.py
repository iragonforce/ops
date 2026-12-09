#!/usr/bin/env python3
"""Isolated three-node integration tests using real local rsync, no SSH."""
import importlib.util
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "mesh", str(pathlib.Path(__file__).resolve().parents[1] / "scripts/rsync-mesh-engine.py"))
mesh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mesh)


class PureTests(unittest.TestCase):
    def test_validation(self):
        for path in ("../root", "a/../b", "/foo", ".rsync-mesh-conflicts/foo",
                     "a/.rsync-mesh-events/test", ""):
            self.assertFalse(mesh.valid_path(path))
        self.assertTrue(mesh.valid_path("a/b c/d.txt"))

    def test_hierarchy_and_events(self):
        ev = lambda path, kind, seq: dict(path=path, kind=kind, clock=seq,
                                         host="tensor", id=f"{seq}.json")
        events = {"a": ev("a", "delete", 1), "a/b": ev("a/b", "delete", 2)}
        self.assertEqual(mesh.active_deletions(events), ["a"])
        events["a"] = ev("a", "revive", 3)
        self.assertEqual(mesh.active_deletions(events), [])

    def test_changes(self):
        deleted = dict(id="d.json", kind="delete", clock=2, host="nexus", path="a")
        self.assertEqual(mesh.proposed_changes(dict(paths=["a"], events={}), set(), {}), (["a"], []))
        self.assertEqual(mesh.proposed_changes(dict(paths=[], events={"a": "d.json"}),
                                               {"a"}, {"a": deleted}), ([], ["a"]))
        self.assertEqual(mesh.proposed_changes(dict(paths=["a"], events={}),
                                               set(), {"a": deleted}), ([], []))


class IntegratedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = pathlib.Path(self.temp.name)
        self.home = {}
        self.root = {}
        for host in ("nexus", "tensor", "qubit"):
            self.home[host] = base / host
            self.root[host] = self.home[host] / "rsync"
            self.root[host].mkdir(parents=True)
            for hidden in mesh.HIDDEN:
                (self.root[host] / hidden).mkdir()
        self.active = {"nexus", "tensor", "qubit"}

    def service(self, host):
        def metadata(_, peer, direction, dry):
            src, dst = ((self.root[peer], self.root[host]) if direction == "pull"
                        else (self.root[host], self.root[peer]))
            if not dry:
                for file in (src / ".rsync-mesh-events").glob("*.json"):
                    target = dst / ".rsync-mesh-events" / file.name
                    if not target.exists():
                        shutil.copy2(file, target)
            return True

        def copy(_, peer, direction, dry):
            src, dst = ((self.root[peer], self.root[host]) if direction == "pull"
                        else (self.root[host], self.root[peer]))
            opts = ["rsync", "-rltp", "--update", "--backup",
                    "--backup-dir=.rsync-mesh-conflicts",
                    "--exclude=/.rsync-mesh-conflicts/",
                    "--exclude=/.rsync-mesh-events/",
                    "--exclude=.DS_Store", "--exclude=._*"]
            if dry:
                opts.append("--dry-run")
            return subprocess.run(opts + [f"{src}/", f"{dst}/"],
                                  capture_output=True).returncode == 0

        def scan(peer):
            return mesh.scan_local(self.root[peer])

        def archive(peer, name, event, dry):
            return mesh.archive_local(self.root[peer], name, event, dry)

        with patch.object(mesh.sys, "argv", ["rsync-mesh-engine.py"]), \
             patch.object(mesh.socket, "gethostname", return_value=host), \
             patch.object(mesh.pathlib.Path, "home", return_value=self.home[host]), \
             patch.object(mesh.os, "getuid", return_value=1000), \
             patch.dict(mesh.os.environ, {"USER": "iragonforce"}), \
             patch.object(mesh, "route_ok", side_effect=lambda h, p: p in self.active), \
             patch.object(mesh, "preflight", side_effect=lambda p: p in self.active), \
             patch.object(mesh, "scan_remote", side_effect=scan), \
             patch.object(mesh, "metadata_rsync", side_effect=metadata), \
             patch.object(mesh, "copy_data", side_effect=copy), \
             patch.object(mesh, "archive_remote", side_effect=archive):
            mesh.main()

    def cycle(self):
        self.service("nexus")
        self.service("tensor")

    def test_delete_recreate_and_offline_peer(self):
        self.cycle()
        name = "test.txt"
        (self.root["qubit"] / name).write_text("hello")
        self.cycle()
        for host in self.root:
            self.assertEqual((self.root[host] / name).read_text(), "hello")

        (self.root["qubit"] / name).unlink()
        self.service("tensor")
        self.service("nexus")
        for host in self.root:
            self.assertFalse((self.root[host] / name).exists(), host)
            if host != "qubit":
                self.assertTrue(list((self.root[host] / ".rsync-mesh-conflicts" / "deleted").rglob(name)))

        (self.root["qubit"] / name).write_text("second")
        self.service("tensor")
        self.service("nexus")
        for host in self.root:
            self.assertEqual((self.root[host] / name).read_text(), "second")

        (self.root["tensor"] / name).unlink()
        self.service("tensor")
        self.assertFalse((self.root["qubit"] / name).exists())
        self.service("nexus")
        self.assertFalse((self.root["nexus"] / name).exists())

        # An offline stale peer must not resurrect a deleted file.
        self.active.remove("qubit")
        (self.root["nexus"] / "offline.txt").write_text("baseline")
        self.service("nexus")
        self.active.add("qubit")
        self.service("tensor")
        self.service("nexus")
        self.active.remove("qubit")
        (self.root["nexus"] / "offline.txt").unlink()
        self.service("nexus")
        self.active.add("qubit")
        self.service("tensor")
        self.assertFalse((self.root["qubit"] / "offline.txt").exists())
        self.service("nexus")
        self.assertFalse((self.root["nexus"] / "offline.txt").exists())

    def test_directory_delete_and_recreate(self):
        folder = self.root["nexus"] / "folder"
        (folder / "sub").mkdir(parents=True)
        (folder / "sub" / "x.txt").write_text("x")
        self.cycle()
        self.cycle()
        shutil.rmtree(folder)
        self.cycle()
        for host in self.root:
            self.assertFalse((self.root[host] / "folder").exists(), host)

        (self.root["qubit"] / "folder" / "sub").mkdir(parents=True)
        (self.root["qubit"] / "folder" / "sub" / "y.txt").write_text("new")
        self.service("tensor")
        self.service("nexus")
        for host in self.root:
            self.assertEqual((self.root[host] / "folder" / "sub" / "y.txt").read_text(), "new")


if __name__ == "__main__":
    unittest.main()
