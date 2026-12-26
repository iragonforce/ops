"""Tests for private, correlated Qdrant pipeline events."""
import os
import sqlite3
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import memory_pipeline_log as audit

LOOKUP = 'a' * 32
TASK = 'b' * 32
JOB = '00112233-4455-6677-8899-aabbccddeeff'
POINT = 'aabbccdd-1122-3344-5566-778899001122'


class PipelineLogTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name)

    def test_routes_and_answer_outcomes_are_distinct(self):
        audit.initialize(self.state)
        for uid, route, answer in [(LOOKUP, 'tensor', 'CITED_WITHOUT_FALLBACK'),
                                   (TASK, 'nexus_cpu', 'ANSWER_AFTER_DISCOVERY')]:
            audit.emit('INFO', 'Lookup', 'CANDIDATES', state=self.state, lookup_id=uid, route=route)
            audit.emit('INFO', 'Answer', answer, state=self.state, lookup_id=uid)
        audit.emit('ERROR', 'Lookup', 'TIMEOUT', state=self.state, lookup_id='f' * 32)
        for event in ['WAITING', 'WAITING', 'EMBEDDING_READY']:
            audit.emit('INFO', 'Embedding', event, state=self.state, job_id=JOB)
        result = audit.summary(iter(audit.entries(self.state, 1)))
        self.assertEqual(result['by_route'], {'tensor': 1, 'nexus_cpu': 1})
        self.assertEqual(result['completed_outcomes']['ANSWER_AFTER_DISCOVERY'], 1)
        self.assertEqual((result['unanswered'], result['embedding_jobs_waiting']), (1, 0))

    def test_opt_in_permissions_and_redacted_fields(self):
        audit.emit('INFO', 'Lookup', 'CANDIDATES', state=self.state, lookup_id=LOOKUP)
        self.assertEqual(list(self.state.iterdir()), [])
        directory = audit.initialize(self.state)
        audit.emit('INFO', 'Lookup', 'CANDIDATES', state=self.state, lookup_id=LOOKUP,
                   points=[POINT], detail='private\nmessage', query='private', source='../../private')
        event, = audit.entries(self.state, 1)
        self.assertRegex(event, rf'^\[\d\d-\d\d-\d\d-\d\d-\d\d\]\[nexus\] \[INFO\]Lookup : CANDIDATES .*{LOOKUP}')
        self.assertNotIn('private', event)
        self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        self.assertEqual((directory / 'pipeline.log').stat().st_mode & 0o777, 0o600)

    def test_unsafe_log_is_not_followed(self):
        directory = audit.initialize(self.state)
        victim = self.state / 'outside'
        victim.write_text('unchanged')
        (directory / 'pipeline.log').symlink_to(victim)
        audit.emit('INFO', 'Lookup', 'CANDIDATES', state=self.state, lookup_id=LOOKUP)
        self.assertEqual(victim.read_text(), 'unchanged')
        self.assertEqual(audit.entries(self.state, 1), [])

    def test_rotation_and_summary_join(self):
        audit.initialize(self.state)
        with patch.object(audit, 'MAX_BYTES', 180):
            for _ in range(8):
                audit.emit('INFO', 'Lookup', 'CANDIDATES', state=self.state, lookup_id='d' * 32)
        self.assertLessEqual(len(audit.entries(self.state, 1)), 4)
        audit.emit('WARNING', 'Lookup', 'NO_MATCHES', state=self.state, lookup_id=LOOKUP)
        audit.emit('INFO', 'Publication', 'PUBLISHED_SOURCE_QUEUED', state=self.state,
                   lookup_id=LOOKUP, task_id=TASK)
        audit.emit('WARNING', 'Admission', 'WAITING', state=self.state, task_id=TASK, job_id=JOB)
        audit.emit('INFO', 'Index', 'POINT_VERIFIED', state=self.state, task_id=TASK, point_id=POINT)
        audit.emit('INFO', 'Answer', 'CITED_WITHOUT_FALLBACK', state=self.state,
                   lookup_id='c' * 32, point_id=POINT)
        trace = audit.trace(audit.entries(self.state, 1), LOOKUP)
        self.assertEqual(len(trace), 5)
        report = audit.summary(trace)
        self.assertEqual(report['lookups'], 1)
        self.assertEqual(report['cited_without_fallback'], 1)
        self.assertEqual(report['verified_point_reuses'], 1)
        self.assertEqual(report['embedding_jobs_waiting'], 1)

    def test_private_directory_permissions_checked(self):
        directory = audit.initialize(self.state)
        os.chmod(directory, 0o755)
        audit.emit('INFO', 'Lookup', 'CANDIDATES', state=self.state, lookup_id=LOOKUP)
        self.assertEqual(list(directory.iterdir()), [])

    def test_trace_joins_published_blob_across_revisions(self):
        audit.initialize(self.state)
        source = 'docs/current/host-operations.md'
        blob = '1' * 40
        for lookup, task, rev in [(LOOKUP, TASK, '2' * 40), (None, 'c' * 32, '3' * 40)]:
            audit.emit('INFO', 'Publication', 'PUBLISHED_SOURCE_QUEUED', state=self.state,
                       lookup_id=lookup, task_id=task, source=source, blob=blob, revision=rev)
        audit.emit('INFO', 'Index', 'POINT_VERIFIED', state=self.state, task_id='c' * 32, point_id=POINT)
        self.assertEqual(len(audit.trace(audit.entries(self.state), LOOKUP)), 3)

    def test_tensor_readback_uses_only_existing_embedding_receipt(self):
        path = self.state / 'broker.sqlite3'
        with sqlite3.connect(path) as con:
            con.execute('CREATE TABLE jobs (id, kind, remote_id, state, request, result)')
            con.execute('INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?)',
                        (JOB, 'embedding_batch', POINT, 'completed', 'private prompt', 'private result'))
        self.assertEqual(audit.tensor_receipt(JOB, path),
                         {'job_id': JOB, 'tensor_job_id': POINT, 'state': 'completed'})
        with self.assertRaises(ValueError):
            audit.tensor_receipt('not a UUID', path)

    def test_since_requires_timezone_and_filters(self):
        audit.initialize(self.state)
        audit.emit('INFO', 'Lookup', 'STARTED', state=self.state, lookup_id=LOOKUP)
        self.assertEqual(len(audit.entries(self.state, since=audit.parse_since('2020-01-01T10:00:00Z'))), 1)
        self.assertEqual(audit.entries(self.state, since=audit.parse_since('2090-01-01T10:00:00-05:00')), [])
        with self.assertRaises(ValueError):
            audit.parse_since('2026-12-19T16:00:00')
