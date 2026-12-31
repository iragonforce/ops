"""Characterize both Docker severity policies without running any host collectors."""

import ast
import io
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch


LOCAL = Path(__file__).resolve().parents[2] / 'hosts/nexus/files/usr/local'
RETAINED = 'hermes-tensor-production-worker-before-handoff'


class ContainerStateTest(unittest.TestCase):
    def test_reporters_keep_distinct_severities_and_rollback_exception(self):
        # Name, State.Status, health, ps reporter, local reporter.
        cases = [
            ('web', 'running', 'healthy', 0, 0),
            ('booting', 'running', 'starting', 1, 1),
            ('broken', 'running', 'unhealthy', 2, 2),
            ('unprobed', 'running', None, 0, 0),
            ('paused', 'paused', None, 1, 2),
            ('created', 'created', None, 1, 2),
            ('retry', 'restarting', None, 1, 2),
            (RETAINED + '-other', 'exited', None, 2, 2),
            (RETAINED, 'exited', None, 0, 0),
            (RETAINED, 'running', 'healthy', 2, 2),
        ]
        ps_lines, containers = [], []
        for name, state, health, _, _ in cases:
            status = {'Status': state}
            if health:
                status['Health'] = {'Status': health}
            containers.append({'Name': '/' + name, 'State': status, 'RestartCount': 0})
            ps_lines.append(f'{name}\t{state}\t{state} ({health})')

        script = LOCAL / 'sbin/docker-checkmk'
        result = subprocess.CompletedProcess([], 0, '\n'.join(ps_lines))
        with patch('subprocess.run', return_value=result), patch('sys.stdout', io.StringIO()) as out:
            exec(compile(script.read_text(), str(script), 'exec'), {'__name__': 'fixture'})
        self.assertEqual([line.split('"')[:2] for line in out.getvalue().splitlines()[1:]],
                         [[f'{code} ', 'Docker ' + name] for name, _, _, code, _ in cases])

        # This script also reads private state at module level. Only execute its Docker loop.
        local = LOCAL / 'libexec/checkmk/local-checks.py'
        tree = ast.parse(local.read_text())
        loop, = [node for node in ast.walk(tree) if isinstance(node, ast.For)
                 and isinstance(node.iter, ast.Name) and node.iter.id == 'containers']
        events = []
        code = compile(ast.Module(body=[loop], type_ignores=[]), str(local), 'exec')
        exec(code, {'containers': containers, 'usage': {}, 'emit': lambda *args: events.append(args)})
        self.assertEqual([event[:2] for event in events],
                         [(severity, 'Docker ' + name) for name, _, _, _, severity in cases])
