"""No Docker, privileged namespace, network, or migration files are used."""

import ast
import io
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2] / 'hosts/nexus/files'
SOURCE = ROOT / 'usr/local/sbin/container-routing'


class RoutingTest(unittest.TestCase):
    def setUp(self):
        self.source = SOURCE.read_text()
        self.code = compile(self.source, str(SOURCE), 'exec')
        self.commands = []
        self.running = {'adguard-home': 10}

    def fake_run(self, argv, **kwargs):
        args = list(argv)
        self.commands.append(args)
        if args[:2] == ['docker', 'inspect']:
            name = args[-1]
            self.assertEqual(args[2:-1], ['--type', 'container', '--format',
                                          '{{.State.Running}} {{.State.Pid}}'])
            if name == 'cloudflared' and name not in self.running:
                return subprocess.CompletedProcess(args, 1, '')
            pid = self.running.get(name, 0)
            return subprocess.CompletedProcess(args, 0, f'true {pid}\n' if pid else 'false 0\n')
        elif args[-4:] == ['ip', '-j', '-4', 'addr']:
            address = {'10': '192.168.3.2', '11': '192.168.5.20', '12': '172.30.240.250'}[args[2]]
            data = [{'ifname': 'fixture0', 'addr_info': [{'local': address}]}]
        elif args[-3:] == ['ip', '-j', 'rule']:
            data = [{'priority': 27003}] if args[2] == '10' else []
        else:
            self.assertTrue('replace' in args or 'add' in args)
            data = []
        return subprocess.CompletedProcess(args, 0, json.dumps(data))

    def invoke(self, *args, yaml=None):
        with patch.object(sys, 'argv', ['container-routing', *args]), \
             patch.object(sys, 'stderr', io.StringIO()), \
             patch('os.umask'), patch.object(Path, 'mkdir') as mkdir, \
             patch.object(Path, 'read_text', side_effect=FileNotFoundError('no snapshot')) as read, \
             patch.object(Path, 'write_text', side_effect=AssertionError('unexpected write')), \
             patch('subprocess.run', side_effect=self.fake_run), \
             patch.dict(sys.modules, {'yaml': yaml}):
            exec(self.code, {'__name__': '__main__', '__file__': str(SOURCE)})
            read.assert_not_called()
            mkdir.assert_not_called()

    def test_routes_ignore_missing_snapshot_even_if_yaml_is_installed(self):
        self.invoke('routes', yaml=object())

    def test_routes_need_no_migration_state_or_yaml(self):
        self.invoke('routes')
        self.assertEqual([a[-1] for a in self.commands if a[0] == 'docker'],
                         ['adguard-home', 'nginx-proxy-manager', 'cloudflared'])
        self.assertEqual([a for a in self.commands if a[0] == 'ip'], [
            ['ip', 'route', 'replace', f'192.168.{v}.0/24', 'dev', f'nexus-mv{v}',
             'src', f'192.168.{v}.254'] for v in range(2, 6)])
        self.assertEqual(sum(a[0] == 'nsenter' and 'replace' in a for a in self.commands), 2)
        self.assertFalse(any('add' in a for a in self.commands))

    def test_proxy_and_tunnel_routes_are_distinct(self):
        self.running.update({'nginx-proxy-manager': 11, 'cloudflared': 12})
        self.invoke('routes')
        self.assertEqual([a for a in self.commands if 'add' in a], [
            ['nsenter', '-t', '11', '-n', 'ip', 'rule', 'add', 'priority', '27005',
             'from', '192.168.5.20/32', 'lookup', '105']])
        self.assertIn(['nsenter', '-t', '12', '-n', 'ip', 'route', 'replace', '192.168.1.2/32',
                       'via', '172.30.240.1', 'dev', 'fixture0', 'src', '172.30.240.250'], self.commands)

    def test_invalid_action_cannot_enter_migration(self):
        for args in ((), ('typo',), ('routes', 'extra')):
            with self.subTest(args=args):
                with self.assertRaises(SystemExit) as stop:
                    self.invoke(*args)
                self.assertEqual(stop.exception.code, 2)
        self.assertEqual(self.commands, [])

    def test_rollout_indexes_once_and_preserves_original_project(self):
        module: dict[str, Any] = {'__name__': 'routing_fixture'}
        with patch.object(Path, 'read_text', side_effect=AssertionError('import read')), \
             patch.object(Path, 'mkdir', side_effect=AssertionError('import write')), \
             patch('subprocess.run', side_effect=AssertionError('import command')):
            exec(self.code, module)
        snapshot = {name: {'Config': {'Labels': {'com.docker.compose.project': 'original'}}}
                    for name in ('first', 'second', 'otbr')}
        model = {'services': {n: {'networks': ['docker-vlan']} for n in snapshot}}
        file = Path('fixture/compose.yaml')
        with patch.dict(sys.modules, {'yaml': SimpleNamespace(safe_load=json.loads)}), \
             patch.object(Path, 'glob', return_value=[file]) as scan, \
             patch.object(Path, 'read_text', return_value=json.dumps(model)) as read, \
             patch('subprocess.run', return_value=subprocess.CompletedProcess([], 0, '')) as run, \
             patch.object(sys, 'stdout', io.StringIO()):
            module['source_routes'] = lambda: None
            module['rollout'](snapshot)
        scan.assert_called_once()
        read.assert_called_once()
        self.assertEqual([call.args[0] for call in run.call_args_list], [
            ('docker', 'compose', '--project-name', 'original', '-f', str(file),
             'up', '-d', '--no-deps', '--pull', 'never', n) for n in ('first', 'second')])

    def test_bad_snapshot_stops_before_any_migration(self):
        for action in ('prepare', 'rollout', 'ipv6'):
            with self.subTest(action=action), patch.object(sys, 'argv', ['container-routing', action]), \
                 patch.object(sys, 'stderr', io.StringIO()), patch('os.umask'), \
                 patch.object(Path, 'read_text', return_value='[]'), \
                 patch.object(Path, 'write_text') as write, patch('subprocess.run') as run:
                with self.assertRaises(SystemExit) as stop:
                    exec(self.code, {'__name__': '__main__'})
                self.assertEqual(stop.exception.code, 1)
                run.assert_not_called()
                write.assert_not_called()

    def test_migration_unit_copies_match_installed_sources(self):
        literals = {n.value for n in ast.walk(ast.parse(self.source)) if isinstance(n, ast.Constant)
                    and isinstance(n.value, str) and n.value.startswith('[Unit]')}
        for suffix in ('service', 'timer'):
            unit = ROOT / f'etc/systemd/system/container-routing.{suffix}'
            self.assertIn(unit.read_text(), literals)
