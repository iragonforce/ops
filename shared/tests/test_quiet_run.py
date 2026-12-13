"""Silent-success command runner tests (isolated; no live services)."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/quiet-run.sh'


class QuietRunTests(unittest.TestCase):
    def run_command(self, *command):
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, TMPDIR=temp)
            completed = subprocess.run(
                ['/usr/bin/bash', str(SCRIPT), '--', *command],
                capture_output=True, text=True, env=env, timeout=10,
            )
            self.assertEqual(list(Path(temp).iterdir()), [], 'log was not cleaned up')
            return completed

    def test_success_is_completely_silent(self):
        result = self.run_command(sys.executable, '-c',
                                  'import sys; print("noise"); print("warning", file=sys.stderr)')
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertEqual(result.stderr, '')

    def test_failed_command_prints_only_failure_and_its_output(self):
        result = self.run_command(sys.executable, '-c',
                                  'import sys; print("diagnostic"); sys.exit(23)')
        self.assertEqual(result.returncode, 23)
        self.assertEqual(result.stdout, '')
        self.assertIn('FAILED (exit 23):', result.stderr)
        self.assertIn('diagnostic', result.stderr)

    def test_unittest_failure_filters_unrelated_stdout(self):
        program = (
            'import sys; '
            'print("NOISE FROM UNRELATED TEST"); '
            'print("FAIL: test_example (test_demo.Tests.test_example)"); '
            'print("Traceback (most recent call last):"); '
            'print("AssertionError: expected True"); '
            'print("======================================================================"); '
            'print("FAILED (failures=1)"); '
            'sys.exit(1)'
        )
        result = self.run_command(sys.executable, '-c', program)
        self.assertEqual(result.returncode, 1)
        self.assertIn('AssertionError: expected True', result.stderr)
        self.assertIn('FAILED (failures=1)', result.stderr)
        self.assertNotIn('NOISE FROM UNRELATED TEST', result.stderr)

    def test_success_not_exposed_as_failure(self):
        result = self.run_command('/usr/bin/true')
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, result.stderr)

    def test_missing_command_is_an_error(self):
        result = self.run_command()
        self.assertEqual(result.returncode, 64)
        self.assertIn('missing command', result.stderr)


if __name__ == '__main__':
    unittest.main()
