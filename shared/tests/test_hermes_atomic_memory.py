"""Regressions for source-only, durable feature-memory ingestion."""

import importlib
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
memory = importlib.import_module('hermes_atomic_memory')

REPORT = 'docs/current/minecraft-backups.md'
BODY = '# Minecraft\n\n## Backup cadence\n\nThe managed backup timer runs weekly on Nexus.\n\n## Restore\n\nA restore uses a verified snapshot in an isolated server.\n'


class AtomicMemoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name) / 'state'
        self.repo = Path(directory.name) / 'ops'
        self.repo.mkdir()
        self.git('init', '-q')
        self.git('config', 'user.name', 'test')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('remote', 'add', 'origin', 'https://github.com/iragonforce/ops')
        (self.repo / REPORT).parent.mkdir(parents=True)
        (self.repo / REPORT).write_text(BODY)
        self.publish()

    def git(self, *args):
        return subprocess.run(['git', '-C', self.repo, *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def publish(self):
        self.git('add', '.')
        self.git('commit', '-qm', 'published feature evidence')
        self.rev = self.git('rev-parse', 'HEAD')
        self.git('update-ref', memory.PUBLISHED_REF, self.rev)

    def test_references_only_and_idempotent_capture(self):
        messages = [
            {'role': 'tool', 'content': 'docs/current/irrelevant.md'},
            {'role': 'assistant', 'content': f'We verified {REPORT} and discussed a private issue.',
             'reasoning_content': 'do not stage this'},
        ]
        with patch.object(memory, 'DEFAULT_REPO', self.repo), patch.object(memory, 'DEFAULT_STATE', self.state):
            ids = memory.enqueue_from_messages(messages, trigger='pre_compaction', query='Minecraft weekly backup')
            self.assertEqual(ids, memory.enqueue_from_messages(messages, trigger='pre_compaction',
                                                               query='Minecraft weekly backup'))
        self.assertEqual(len(ids), 1)
        staged = next((self.state / 'atomic-memory').glob('*.request')).read_text()
        self.assertIn(REPORT, staged)
        for excluded in ('private issue', 'irrelevant', 'reasoning', 'do not stage'):
            self.assertNotIn(excluded, staged)

    def test_atomic_records_are_exact_published_evidence_and_stale_text_fails(self):
        task_id = memory.enqueue(self.repo, self.state, REPORT, trigger='project_report')
        candidates = {'facts': [
            {'line_start': 5, 'line_end': 5, 'focus': 'Minecraft backup cadence', 'status': 'verified'},
            {'line_start': 9, 'line_end': 9, 'focus': 'Minecraft restore procedure', 'status': 'verified'},
        ]}
        records = memory.select_records(self.repo, memory.read_task(self.state, task_id), lambda *_: candidates)
        self.assertEqual(len(records), 2)
        self.assertNotEqual(records[0][0], records[1][0])
        payload = records[0][1]
        self.assertEqual(payload['text'], 'The managed backup timer runs weekly on Nexus.')
        self.assertTrue(memory.matches_current(payload, self.rev, {}, repo=self.repo))
        (self.repo / REPORT).write_text(BODY.replace('runs weekly', 'runs daily'))
        self.publish()
        self.assertFalse(memory.matches_current(payload, self.rev, {}, repo=self.repo))
        self.assertTrue(memory.matches_current(records[1][1], self.rev, {}, repo=self.repo))

    def test_unavailable_broker_preserves_selection_and_replays_only_one_model_call(self):
        task_id = memory.enqueue(self.repo, self.state, REPORT, trigger='project_report')
        selection = {'facts': [{'line_start': 5, 'line_end': 5,
                                'focus': 'Minecraft backup cadence', 'status': 'verified'}]}
        calls = []
        def select(*args):
            calls.append(args)
            return selection
        def unreachable(_request):
            raise ConnectionError('socket offline')
        def empty_readback(url, _data):
            self.assertTrue(url.endswith('/points'))
            return {'result': []}
        for _ in range(2):
            self.assertEqual(memory.reconcile(self.repo, self.state, empty_readback, 'http://qdrant',
                                              gemini=select, broker=unreachable)['error_ConnectionError'], 1)
        self.assertEqual(len(calls), 1)
        self.assertTrue(memory.read_task(self.state, task_id))
