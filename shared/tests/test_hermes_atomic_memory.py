"""Regressions for source-only, durable feature-memory ingestion."""

import importlib
import json
from collections import Counter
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

    def test_retirement_exact_and_reversible(self):
        opts = dict(trigger='project_report')
        tid = memory.enqueue(self.repo, self.state, REPORT, **opts)
        folder = memory.spool(self.state)
        row = memory.deferred_rows(self.repo, self.state, {}, '2099-01-01T00:00:00Z', None, '')
        self.assertEqual([r['task_id'] for r in row], [tid])
        selected = folder / (tid + '.selected')
        selected.touch()
        with self.assertRaises(ValueError):
            memory.move_deferred(self.state, row)
        selected.unlink()
        memory.move_deferred(self.state, row)
        memory.move_deferred(self.state, row)
        self.assertIsNone(memory.enqueue(self.repo, self.state, REPORT, **opts))
        self.assertFalse((folder / (tid + '.request')).exists())
        memory.move_deferred(self.state, row, restore=True)
        self.assertTrue((folder / (tid + '.request')).is_file())

    def test_deterministic_only_queues_no_empty_requests(self):
        self.assertIsNone(memory.enqueue(self.repo, self.state, REPORT, trigger='project_report', deterministic_only=True))
        self.assertFalse(list(memory.spool(self.state).glob('*.request')))
        (self.repo / REPORT).write_text('# Check\n- Verified: Nexus backup restore validation completed without error.\n')
        self.publish()
        first = memory.enqueue(self.repo, self.state, REPORT, trigger='investigation', deterministic_only=True)
        self.assertTrue(first)
        self.assertEqual(first, memory.enqueue(self.repo, self.state, REPORT, trigger='project_report'))
        self.assertEqual(memory.deferred_rows(self.repo, self.state, {}, '2099-01-01T00:00:00Z', None, ''), [])

    def test_all_published_facts(self):
        facts = [f'- Verified: Nexus backup validation number {n} passed the isolated restore check.'
                 for n in range(20)]
        text = '\n'.join(['# Checks', *facts, facts[0], '```', facts[0] + ' hidden', '```'])
        (self.repo / REPORT).write_text(text + '\n')
        self.publish()
        task_id = memory.enqueue(self.repo, self.state, REPORT, trigger='project_report')
        task = memory.read_task(self.state, task_id)
        records = memory.deterministic_records(None, task, repo=self.repo)
        self.assertEqual(len(records), 20)
        self.assertEqual({p['text'] for _, p in records}, set(facts))
        self.assertEqual(len({pid for pid, _ in records}), 20)
        self.assertEqual(records, memory.deterministic_records(None, task, repo=self.repo))

    def test_resume_verified_groups(self):
        self.git('update-ref', 'refs/remotes/origin/main', self.rev)
        project = memory.Project('iragonforce/example', 'main', self.repo)
        (self.repo / REPORT).write_text('# Checks\n' + ''.join(
            f'- Verified: Backup schedule {n} has passed weekly validation on Nexus.\n' for n in range(20)))
        self.publish()
        self.git('update-ref', project.ref, self.rev)
        tid = memory.enqueue(self.repo, self.state, REPORT, trigger='project_report', project=project)
        path = memory.spool(self.state)
        points, sizes = {}, []

        def reconcile(task, records, *args, **kwargs):
            sizes.append(len(records))
            for pid, data in records:
                points[pid] = {'id': pid, 'payload': data}
            return len(sizes) != 2

        def get(url, data):
            return {'result': [points[pid] for pid in data['ids'] if pid in points]}

        with patch.object(memory, 'reconcile_task', side_effect=reconcile), \
                patch.object(memory.chat, 'gemini_json', side_effect=AssertionError):
            for i in range(5):
                stats = memory.reconcile(self.repo, self.state, get, 'http://qdrant',
                                         projects={project.name: project}, defer_gemini=True)
                if not i:
                    self.assertEqual(stats.get('selected_facts'), 20)
                self.assertEqual((path / (tid + '.done')).exists(), i == 4)
        self.assertEqual(sizes, [6, 6, 6, 6, 2])
        self.assertEqual(stats['verified_facts'], 20)
        self.assertEqual(len(json.loads((path / (tid + '.done')).read_text())['verified_points']), 20)

    def test_coverage_and_legacy_repair(self):
        (self.repo / REPORT).write_text('# Test\n- Verified: Nexus runs an isolated backup validation weekly.\n')
        self.publish()
        self.git('update-ref', 'refs/remotes/origin/main', self.rev)
        project = memory.Project('iragonforce/example', 'main', self.repo)
        opts = dict(trigger='project_report', project=project)
        old = memory.enqueue(self.repo, self.state, REPORT, **opts)
        memory.write_once(memory.spool(self.state), old + '.done', {'verified_points': []})
        repair = memory.enqueue(self.repo, self.state, REPORT, repair=True, **opts)
        self.assertNotEqual(old, repair)
        self.assertEqual(repair, memory.enqueue(self.repo, self.state, REPORT, repair=True, **opts))
        pid, data = memory.deterministic_records(project, memory.read_task(self.state, repair))[0]
        rows = []
        def status():
            return memory.coverage(project, REPORT, self.rev, lambda *a: {'result': rows}, 'test')
        self.assertEqual(status()['missing'], [pid])
        rows.append({'id': pid, 'payload': dict(data, line_start=123)})
        self.assertFalse(status()['conflicts'])
        rows[0]['payload']['text'] = 'tampered'
        self.assertEqual(status()['conflicts'], [pid])

    def test_ops_verified_markdown_is_selected_while_gemini_is_deferred(self):
        line = '- Verified: Nexus Hermes checks the published backup schedule before reporting the cadence.'
        fenced = '- Verified: This example must never become a durable backup fact.'
        hidden = '- Verified: This commented example is not a published backup fact.'
        report = 'docs/changes/2026-12-14-backup-check.md'
        (self.repo / report).parent.mkdir(parents=True)
        (self.repo / report).write_text(f'# Backup check\n\n{line}\n')
        (self.repo / REPORT).write_text(
            f'# Backup cadence\n\n```text\n{fenced}\n```\n<!--\n{hidden}\n-->\n{line}\n')
        self.publish()
        current_id = memory.enqueue(self.repo, self.state, REPORT, trigger='project_report')
        report_id = memory.enqueue(self.repo, self.state, report, trigger='project_report')
        with patch.object(memory, 'reconcile_task', return_value=True), \
                patch.object(memory.chat, 'gemini_json', side_effect=AssertionError('unexpected model call')) as model:
            stats = memory.reconcile(self.repo, self.state, None, 'http://qdrant', defer_gemini=True)
            model.assert_not_called()
        self.assertEqual(stats['deterministic_selections'], 2)
        self.assertEqual(stats['completed'], 2)

        def selected(task_id):
            entries = json.loads(memory.read_private(memory.spool(self.state), f'{task_id}.selected'))
            self.assertEqual(len(entries), 1)
            return entries[0][1]

        current = selected(current_id)
        historical = selected(report_id)
        self.assertEqual(current['text'], line)
        self.assertEqual(current['line_start'], 9)
        self.assertTrue(memory.matches_current(current, self.rev, {}, repo=self.repo))
        self.assertTrue(historical['historical_only'])
        self.assertFalse(memory.matches_current(historical, self.rev, {}, repo=self.repo))
        (self.repo / REPORT).write_text(f'# Backup cadence\n\n```text\n{line}\n```\n')
        self.publish()
        self.assertFalse(memory.matches_current(current, self.rev, {}, repo=self.repo))

    def test_ops_deterministic_selection_refuses_unpublished_revision(self):
        published = self.rev
        (self.repo / REPORT).write_text('# Backup\n\n- Verified: Nexus checks the published backup schedule weekly.\n')
        self.publish()
        unpublished = self.rev
        self.git('update-ref', memory.PUBLISHED_REF, published)
        with self.assertRaises(subprocess.CalledProcessError):
            memory.deterministic_records(None, {'source': REPORT, 'revision': unpublished}, repo=self.repo)

    def test_ops_discovery_queues_current_markdown_and_keeps_dated_reports(self):
        self.assertEqual(memory.discover_reports(self.repo, self.state), 0)
        plain = 'docs/current/no-verified-bullet.md'
        example = 'docs/current/example-only.md'
        oversized = 'docs/current/oversized.md'
        report = 'docs/changes/2026-12-14-backup-cadence.md'
        (self.repo / report).parent.mkdir(parents=True)
        line = '- Verified: Nexus Hermes checks the published weekly backup cadence before reporting it.\n'
        (self.repo / REPORT).write_text(f'# Backup cadence\n\n{line}')
        (self.repo / plain).write_text('# Background\n\nNo reviewed claim.\n')
        (self.repo / example).write_text(f'# Example\n\n```text\n{line}```\n')
        (self.repo / oversized).write_text(f'# Oversized\n\n{line}' + 'x' * 24000)
        (self.repo / report).write_text('# Historical backup rollout\n\nLegacy report without a marker.\n')
        self.publish()
        self.assertEqual(memory.discover_reports(self.repo, self.state), 2)
        self.assertEqual(memory.discover_reports(self.repo, self.state), 0)
        requests = list(memory.spool(self.state).glob('*.request'))
        self.assertEqual({memory.read_task(self.state, p.stem)['source'] for p in requests},
                         {REPORT, report})

    def test_legacy_capture_uses_only_verified_evidence_in_deterministic_mode(self):
        (self.repo / REPORT).write_text('# Backups\n\n- Verified: The Nexus backup timer runs weekly.\n')
        self.publish()
        tid = memory.enqueue(self.repo, self.state, REPORT, trigger='investigation', query='Nexus backup schedule')
        root = memory.spool(self.state)
        (self.state / 'deterministic-only').touch()
        with patch.object(memory, 'reconcile_task', side_effect=[False, True]) as check:
            first = memory.reconcile(self.repo, self.state, None, 'http://qdrant', defer_gemini=True)
            self.assertEqual(first['pending'], 1)
            self.assertFalse((root / (tid + '.done')).exists())
            stats = memory.reconcile(self.repo, self.state, None, 'http://qdrant', defer_gemini=True)
        self.assertEqual(stats['completed'], 1)
        self.assertEqual(stats.get('gemini_calls', 0), 0)
        self.assertIsNone(check.call_args.args[0]['query'])
        self.assertEqual(memory.read_task(self.state, tid)['query'], 'Nexus backup schedule')
        self.assertEqual(len(json.loads((root / (tid + '.done')).read_bytes())['verified_points']), 1)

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

    def test_audit_traces_a_durable_wait_into_verified_indexing(self):
        self.state.mkdir()
        memory.pipeline.initialize(self.state)
        (self.repo / REPORT).write_text('# Backups\n\n- Verified: Nexus checks the weekly backup schedule before reporting it.\n')
        self.publish()
        task_id = memory.enqueue(self.repo, self.state, REPORT, trigger='project_report')
        points = {}

        def qdrant(url, data, method=None):
            if url.endswith('/points'):
                return {'result': [points[p] for p in data['ids'] if p in points]}
            if url.endswith('/points?wait=true'):
                points.update({p['id']: p for p in data['points']})
                return {'status': 'ok', 'result': {'status': 'completed'}}
            self.assertTrue(url.endswith('/points/query'))
            return {'result': {'points': list(points.values())}}

        submitted = {}

        def broker(msg):
            if msg['op'] == 'gpu-submit':
                submitted[msg['request_id']] = msg['inputs']
                return {'job_id': msg['request_id'], 'state': 'pending'}
            job = msg['job_id']
            inputs = submitted[job]
            if not ready:
                return {'job_id': job, 'state': 'pending'}
            return {'job_id': job, 'state': 'completed', 'result': {
                'revision': memory.REVISION, 'digest': memory.digest(inputs),
                'vectors': [[0.1] * 4096 for _ in inputs]}}

        ready = False
        options = dict(broker=broker, defer_gemini=True)
        result = memory.reconcile(self.repo, self.state, qdrant, 'http://qdrant', **options)
        self.assertEqual(result.get('pending'), 1)
        ready = True
        result = memory.reconcile(self.repo, self.state, qdrant, 'http://qdrant', **options)
        self.assertEqual(result.get('completed'), 1)
        trace = memory.pipeline.trace(memory.pipeline.entries(self.state, 1), task_id)
        for status in ('PUBLISHED_SOURCE_QUEUED', 'WAITING', 'EMBEDDING_READY', 'POINT_VERIFIED'):
            self.assertTrue(any(f' : {status} ' in row for row in trace), status)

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

    def test_project_discovery_persists_branch_specific_verified_selection_without_gemini(self):
        source = REPORT
        self.git('remote', 'set-url', 'origin', 'https://github.com/iragonforce/example')
        (self.repo / source).write_text('# Backup cadence\n\n- Verified: Example runs backup checks every Saturday before maintenance.\n')
        self.publish()
        self.git('update-ref', 'refs/remotes/origin/main', self.rev)
        project = memory.Project('iragonforce/example', 'main', self.repo)
        self.assertEqual(memory.discover_project(project, self.state), 1)
        self.assertEqual(memory.discover_project(project, self.state), 0)
        request = next(memory.spool(self.state).glob('*.request'))
        task = memory.read_task(self.state, request.stem)
        self.assertEqual((task['repository'], task['branch']), (project.name, project.branch))
        selection = memory.deterministic_records(project, task)
        _, payload = selection[0]
        self.assertEqual(payload['indexed_snapshot_commit'], self.rev)
        self.assertEqual(payload['line_start'], 3)
        self.assertTrue(memory.matches_current(payload, self.rev, {}, project=project))
        (self.repo / source).write_text(f'# Backup cadence\n\n{payload["text"]}  \n')
        self.publish()
        self.git('update-ref', 'refs/remotes/origin/main', self.rev)
        self.assertTrue(memory.matches_current(payload, self.rev, {}, project=project))
        for old_evidence in (f'```md\n{payload["text"]}\n```', f'<!--\n{payload["text"]}\n-->'):
            (self.repo / source).write_text(f'# Backup cadence\n\n{old_evidence}\n')
            self.publish()
            self.git('update-ref', 'refs/remotes/origin/main', self.rev)
            self.assertFalse(memory.matches_current(payload, self.rev, {}, project=project))

    def test_rewritten_tip_retires_old_current_facts_and_preserves_published_history(self):
        old = self.rev
        self.git('update-ref', 'refs/remotes/origin/main', old)
        project = memory.Project('iragonforce/example', 'main', self.repo)
        self.assertEqual(memory.discover_project(project, self.state), 1)
        self.git('switch', '--orphan', 'replacement')
        (self.repo / REPORT).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / REPORT).write_text('# Replacement\n\n- Verified: The replacement branch publishes new project evidence.\n')
        self.publish()
        self.git('update-ref', project.incoming, self.rev)
        with self.assertRaises(subprocess.CalledProcessError):
            project.revision()
        project.accept(self.rev)
        self.assertEqual(project.revision(), self.rev)
        project.verify_published(old)
        self.assertEqual(memory.discover_project(project, self.state), 1)

    def test_deferred_gemini_does_not_block_deterministic_project_work(self):
        old = memory.enqueue(self.repo, self.state, REPORT, trigger='project_report')
        source = REPORT
        (self.repo / source).write_text('# Project verification\n\n- Verified: Example checks the backup report before accepting a scheduled run.\n')
        self.publish()
        self.git('update-ref', 'refs/remotes/origin/main', self.rev)
        project = memory.Project('iragonforce/example', 'main', self.repo)
        self.assertEqual(memory.discover_project(project, self.state), 1)
        with patch.object(memory, 'reconcile_task', return_value=True), \
                patch.object(memory.chat, 'gemini_json', side_effect=AssertionError('quota call')) as gemini:
            stats = memory.reconcile(self.repo, self.state, None, 'http://qdrant', limit=1,
                                     projects={project.name: project}, defer_gemini=True)
        gemini.assert_not_called()
        self.assertEqual(stats['deferred_gemini'], 1)
        self.assertEqual(stats['deterministic_selections'], 1)
        self.assertEqual(stats['completed'], 1)
        self.assertFalse((memory.spool(self.state) / f'{old}.done').exists())

    def test_project_facts_have_distinct_queries_and_crowded_results_can_be_verified(self):
        (self.repo / REPORT).write_text(
            '# Features\n\n- Verified: Example verifies each backup before storage.\n'
            '- Verified: Example validates each restore on a disposable instance.\n')
        self.publish()
        self.git('update-ref', 'refs/remotes/origin/main', self.rev)
        project = memory.Project('iragonforce/example', 'main', self.repo)
        task_id = memory.enqueue(self.repo, self.state, REPORT, trigger='project_report', project=project)
        task = memory.read_task(self.state, task_id)
        records = memory.deterministic_records(project, task)
        self.assertEqual(len({payload['focus'] for _, payload in records}), 2)
        def request(_url, body):
            restricted = any('has_id' in part for part in body['filter']['must'])
            return {'result': {'points': [{'id': pid} for pid, _ in records] if restricted else []}}
        metrics = Counter()
        with patch.object(memory, 'embedded', return_value=[[0.1], [0.2]]), \
                patch.object(memory, 'stored_points', return_value=dict(records)):
            self.assertTrue(memory.reconcile_task(task, records, request, 'http://qdrant', None, metrics))
        self.assertEqual(metrics['retrieval_misses'], 2)
        self.assertEqual(metrics['publication_retrieval_hits'], 2)
