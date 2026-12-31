"""Exercise the real boot dispatcher and preflight with an isolated command path."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


LOCAL = Path(__file__).resolve().parents[2] / 'hosts/nexus/files/usr/local'


class StackTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.log = self.root / 'calls'
        self.log.touch()
        self.env = {'PATH': str(self.root), 'CALLS': str(self.log), 'PYTHONOPTIMIZE': '1',
                    'MODEL': '{"services": {}}'}
        for name in ('grep', 'cat'):
            executable = shutil.which(name)
            if not executable:
                self.fail(f'Missing test dependency: {name}')
            (self.root / name).symlink_to(executable)
        (self.root / 'python3').symlink_to(sys.executable)
        for name in ('findmnt', 'zpool', 'docker', 'arping'):
            stub = self.root / name
            stub.write_text('''#!/bin/bash
printf '%s %s [%s]\\n' "${0##*/}" "$*" "${COMPOSE_PROJECT_NAME-}" >> "$CALLS"
case ${0##*/} in
  findmnt) case ${!#} in
    /mnt/bulk) echo "${POOL:-bulk}" ;;
    /srv/containers/data) echo fast/debian-live ;;
    /srv/containers/builds) echo fast/debian-builds ;;
  esac ;;
  zpool) echo 'all pools are healthy' ;;
  docker) case " $* " in
    *' config '*) printf '%s\\n' "$MODEL"; exit "${CONFIG_EXIT:-0}" ;;
    *' inspect '*) echo "${RUNNING:-false}" ;;
  esac ;;
  arping) exit "${PROBE_EXIT:-1}" ;;
esac
''')
            stub.chmod(0o700)
        source = (LOCAL / 'sbin/stack').read_text()
        self.script = source.replace('/srv/containers/compose/', str(self.root) + '/').replace(
            '/usr/local/lib/stack-preflight.py', str(LOCAL / 'lib/stack-preflight.py'))
        for project in ('checkmk', 'infrastructure'):
            (self.root / project).mkdir()
            (self.root / project / 'compose.yaml').touch()

    def invoke(self, *args):
        self.log.write_text('')
        result = subprocess.run(['/bin/bash', '-c', self.script, 'stack', *args],
                                capture_output=True, text=True, env=self.env, timeout=10)
        return result, self.log.read_text().splitlines()

    def test_invalid_invocations_never_touch_docker(self):
        for args in ((), ('checkmk',), ('checkmk', 'upp'), ('checkmk', 'stop', 'extra'),
                     ('../checkmk', 'up'), ('-bad', 'up')):
            with self.subTest(args=args):
                result, calls = self.invoke(*args)
                self.assertEqual(calls, [])
                self.assertEqual(result.returncode, 2)

    def test_one_render_and_symmetric_project_names(self):
        for name, project, adopt in [('checkmk', 'checkmk', True),
                                     ('infrastructure', 'nexus-infrastructure', False)]:
            with self.subTest(name=name):
                file = self.root / name / 'compose.yaml'
                prefix = f'docker compose -p {project} -f {file}'
                result, calls = self.invoke(name, 'up')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual([x.split()[0] for x in calls],
                                 ['findmnt'] * 3 + ['zpool', 'docker', 'docker'])
                self.assertEqual(calls[-2], f'docker compose -f {file} config --format json [{project}]')
                flag = ' --no-recreate' if adopt else ''
                self.assertEqual(calls[-1], prefix + f' up -d{flag} --wait --wait-timeout 600 []')
                result, calls = self.invoke(name, 'stop')
                self.assertEqual(result.returncode, 0)
                self.assertEqual(calls, [prefix + ' stop []'])

    def test_storage_and_config_errors_block_start(self):
        for key in ('POOL', 'CONFIG_EXIT'):
            with self.subTest(key=key):
                self.env[key] = '1'
                result, calls = self.invoke('checkmk', 'up')
                del self.env[key]
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(any(' up ' in call for call in calls))

    def test_optimized_python_still_checks_binds_and_conflicts(self):
        for service, message in [({'volumes': [{'type': 'bind', 'source': str(self.root / 'absent')}]},
                                  'Missing source'),
                                 ({'networks': {'test': {'ipv4_address': '192.168.5.10'}}},
                                  'Address conflict')]:
            with self.subTest(message=message):
                self.env['MODEL'] = json.dumps({'services': {'example': service}})
                result, calls = self.invoke('checkmk', 'up')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertFalse(any(' up ' in call for call in calls))

    def test_inspect_once_per_service_and_skip_inactive_profiles(self):
        self.env['MODEL'] = json.dumps({'services': {
            'worker': {'container_name': 'custom', 'networks': {
                'one': {'ipv4_address': '192.168.4.2'},
                'two': {'ipv4_address': '192.168.5.3'}}},
            'off': {'profiles': ['manual'], 'volumes': [{'type': 'bind', 'source': str(self.root / 'missing')}]},
        }})
        self.env['PROBE_EXIT'] = '0'
        for running, expected in [('true', 0), ('false', 2)]:
            self.env['RUNNING'] = running
            result, calls = self.invoke('checkmk', 'up')
            self.assertEqual(result.returncode, 0, result.stderr)
            inspected = [v for v in calls if v.startswith('docker inspect')]
            self.assertEqual(len(inspected), 1)
            self.assertIn('--format {{.State.Running}} custom', inspected[0])
            self.assertEqual(sum(v.startswith('arping ') for v in calls), expected)
