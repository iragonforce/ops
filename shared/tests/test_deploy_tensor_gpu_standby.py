"""Preflight contract for guarded Tensor GPU deployment; no live install."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'shared/scripts/deploy-tensor-gpu-standby.sh'
WALLPAPER_SIBLINGS = (
    'tensor-gpu-wallpaper-systemd.py',
    'tensor-gpu-wallpaper-arbiter.py',
    'tensor-gpu-probe.py',
    'tensor-gpu-restore-mailbox.py',
    'tensor-gpu-lifecycle-guard.py',
)


class DeployContractTests(unittest.TestCase):
    def test_bash_script_parses(self):
        subprocess.run(['/usr/bin/bash', '-n', str(SCRIPT)],
                       check=True, capture_output=True, text=True)

    def test_all_wallpaper_siblings_are_bundled_in_library_directory(self):
        body = SCRIPT.read_text()
        for name in WALLPAPER_SIBLINGS:
            with self.subTest(name=name):
                self.assertTrue((ROOT / 'shared/scripts' / name).is_file())
                self.assertIn(f'"shared/scripts/{name}"', body)
                self.assertIn(f'"$HOME/.local/lib/tensor-gpu/{name}"', body)

    def test_missing_library_directory_can_be_created_and_rolled_back(self):
        body = SCRIPT.read_text()
        self.assertIn('mkdir -m 700 -- "$wallpaper_dir"', body)
        self.assertIn('created_runtime=true', body)
        self.assertIn('rmdir -- "$wallpaper_dir"', body)
        self.assertIn('Unsafe wallpaper runtime directory:', body)
        self.assertIn('[[ ! -L "$dst"', body)


if __name__ == '__main__':
    unittest.main()
