#!/usr/bin/env python3
"""No-network regression suite for directed rsync pair isolation and deletion."""
import importlib.util
import pathlib
import shutil
import subprocess
import tempfile
import types
import unittest
from unittest.mock import patch

BASE = pathlib.Path(__file__).resolve().parents[1] / "scripts"
spec = importlib.util.spec_from_file_location("directed", BASE / "rsync-directed-pairs.py")
directed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(directed)
core = directed.core


class RouteTests(unittest.TestCase):
    def test_qubit_prioritizes_both_lan_addresses(self):
        self.assertEqual(
            directed.candidate_addresses("qubit"),
            [("192.168.1.4", "LAN"), ("192.168.1.5", "LAN"),
             ("100.103.67.56", "Tailscale")],
        )

    def test_qubit_can_reach_tensor_and_nexus_lan_first(self):
        self.assertEqual(directed.COORDINATORS["qubit"], ("nexus", "tensor"))
        self.assertEqual(directed.COORDINATORS["nexus"], ("tensor",))
        self.assertEqual(directed.candidate_addresses("tensor")[0][0], "192.168.1.3")
        self.assertEqual(directed.candidate_addresses("nexus")[0][0], "192.168.1.2")
        self.assertEqual(directed.candidate_addresses("tensor")[-1][0], "100.114.178.50")
        self.assertEqual(directed.candidate_addresses("nexus")[-1][0], "100.96.255.81")

    def test_ssh_fallback_after_unreachable_lan(self):
        attempts = []
        def simulated_run(argv, **kwargs):
            address = next(s.split("=", 1)[1] for s in argv if s.startswith("HostName="))
            attempts.append(address)
            return types.SimpleNamespace(returncode=0 if address == "100.103.67.56" else 255)
        with patch.object(directed, "check_lan_route", return_value=True), \
             patch.object(directed.subprocess, "run", side_effect=simulated_run):
            self.assertEqual(directed.pick_address("qubit"),
                             ("100.103.67.56", "Tailscale"))
        self.assertEqual(attempts, ["192.168.1.4", "192.168.1.5", "100.103.67.56"])

    def test_reject_symlinked_host_folder(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary) / "rsync"
            root.mkdir()
            (root / "nexus").symlink_to(pathlib.Path(temporary), target_is_directory=True)
            with self.assertRaises(core.MeshError):
                directed.ensure_directories(root)


class DirectedIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = pathlib.Path(self.temp.name)
        self.paths = {host: base / host / "rsync" for host in directed.HOSTS}
        for root in self.paths.values():
            directed.ensure_directories(root)
        self.state = {host: base / host / "state" for host in directed.HOSTS}

    def pair(self, local, remote):
        left = self.paths[local] / remote
        right = self.paths[remote] / local
        left.joinpath(".rsync-mesh-events").mkdir(exist_ok=True)
        left.joinpath(".rsync-mesh-conflicts").mkdir(exist_ok=True)
        right.joinpath(".rsync-mesh-events").mkdir(exist_ok=True)
        right.joinpath(".rsync-mesh-conflicts").mkdir(exist_ok=True)

        def transfer_journal(root, peer, direction, dry):
            src, dst = (right, left) if direction == "pull" else (left, right)
            if not dry:
                for entry in (src / ".rsync-mesh-events").glob("*.json"):
                    to = dst / ".rsync-mesh-events" / entry.name
                    if not to.exists():
                        shutil.copy2(entry, to)
            return True

        def transfer_data(root, peer, direction, dry):
            src, dst = (right, left) if direction == "pull" else (left, right)
            command = [
                "rsync", "-rltp", "--update", "--backup",
                "--backup-dir=.rsync-mesh-conflicts",
                "--exclude=/.rsync-mesh-conflicts/", "--exclude=/.rsync-mesh-events/",
                "--exclude=.DS_Store", "--exclude=._*",
            ]
            if dry:
                command.append("--dry-run")
            return subprocess.run(command + [str(src) + "/", str(dst) + "/"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0

        with patch.object(directed, "pair_state", return_value=self.state[local] / remote), \
             patch.object(directed, "pick_address", return_value=("192.168.1.5", "LAN")), \
             patch.object(directed, "preflight_remote", return_value=True), \
             patch.object(core, "metadata_rsync", side_effect=transfer_journal), \
             patch.object(core, "scan_remote", return_value=None) as scan, \
             patch.object(core, "copy_data", side_effect=transfer_data), \
             patch.object(core, "archive_remote", side_effect=lambda peer, path, event, dry:
                          core.archive_local(right, path, event, dry)):
            scan.side_effect = lambda peer: core.scan_local(right)
            self.assertTrue(directed.sync_pair(self.paths[local], local, remote))
        return left, right

    def test_isolation_bidirectional_delete_recreate(self):
        # Nexus<->Qubit pair must not deliver to Tensor's unrelated directory.
        nexus = self.paths["nexus"] / "qubit"
        qubit = self.paths["qubit"] / "nexus"
        tensor = self.paths["tensor"] / "qubit"

        self.pair("qubit", "nexus")  # Baseline snapshots
        (nexus / "hello.txt").write_text("from nexus")
        self.pair("qubit", "nexus")
        self.assertEqual((qubit / "hello.txt").read_text(), "from nexus")
        self.assertFalse((tensor / "hello.txt").exists())

        (qubit / "hello.txt").unlink()
        self.pair("qubit", "nexus")
        self.assertFalse((nexus / "hello.txt").exists())
        self.assertFalse((qubit / "hello.txt").exists())
        self.assertTrue(list((nexus / ".rsync-mesh-conflicts" / "deleted").rglob("hello.txt")))

        (qubit / "hello.txt").write_text("recreated on qubit")
        self.pair("qubit", "nexus")
        self.assertEqual((nexus / "hello.txt").read_text(), "recreated on qubit")

        self.pair("qubit", "tensor")  # Entirely different pair
        (self.paths["tensor"] / "qubit" / "second.txt").write_text("from tensor")
        self.pair("qubit", "tensor")
        self.assertEqual((self.paths["qubit"] / "tensor" / "second.txt").read_text(), "from tensor")
        self.assertFalse((self.paths["nexus"] / "qubit" / "second.txt").exists())

    def test_pair_folder_not_broadcast(self):
        self.pair("nexus", "tensor")
        folder = self.paths["tensor"] / "nexus" / "subfolder"
        folder.mkdir()
        (folder / "a.txt").write_text("data")
        self.pair("nexus", "tensor")
        self.assertEqual((self.paths["nexus"] / "tensor" / "subfolder" / "a.txt").read_text(), "data")
        self.assertFalse((self.paths["qubit"] / "tensor" / "subfolder" / "a.txt").exists())


if __name__ == "__main__":
    unittest.main()
