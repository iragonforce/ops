"""Profile-only, idempotent embedding activity without transcript capture."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid
import embedding_activity as activity


class Store:
    def __init__(self):
        self.rows, self.session = [], None

    def get_session(self, sid):
        return self.session

    def create_session(self, sid, source):
        self.session = {'source': source}

    def set_session_title(self, sid, title):
        self.session['title'] = title

    def get_messages(self, sid):
        return self.rows

    def append_message(self, sid, role, **fields):
        self.rows.append(fields)


class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.event = dict(host='tensor', job_id=str(uuid.uuid4()), stage='index',
                          state='running', attempt=1, count=2, model=activity.FP16)
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = Store()

    def test_recover_confirmed_cpu_only_once(self):
        uid = uuid.uuid4().hex
        audit = [('STARTED', {'lookup_id': uid}), ('CANDIDATES', {'route': 'tensor', 'lookup_id': uid}),
                 ('EMBEDDING_FAILURE', {'route': 'nexus_cpu', 'lookup_id': uid})]
        activity.recover_queries(self.home, audit)
        self.assertFalse((self.home / 'embedding-events/events.db').exists())
        audit.append(('CANDIDATES', {'route': 'nexus_cpu', 'lookup_id': uid, 'ts': '1798303710'}))
        for _ in range(2):
            activity.recover_queries(self.home, audit)
            activity.flush(self.home, 'nexus', self.store)
        self.assertEqual(len(self.store.rows), 1)
        self.assertIn('completed', self.store.rows[0]['content'])
        self.assertIn('2026-12-26', self.store.session['title'])

    def test_isolated_submit_import(self):
        import sys
        import tensor_gpu_embedding as worker
        with patch.dict(sys.modules, {'embedding_activity': None}), patch.object(worker, '_module') as load:
            worker.report_embedding(worker.DEFAULT_DB, str(uuid.uuid4()), False, 'queued', 0, ['test'])
            load.return_value.notify.assert_called_once()

    def test_execution_path(self):
        import tensor_gpu_embedding as worker
        db = self.home / 'queue.sqlite3'
        with patch.object(activity, 'notify') as send, patch.object(worker, 'DEFAULT_DB', db, create=True):
            job = worker.submit(db, ['public fixture'])
            with worker.Queue(db) as q:
                claim = q.claim('idle', 'test', kinds=('embedding_batch',))
            worker.run_admitted(db, claim, lambda *_: [[0.25] * 4096])
            self.assertEqual(job, worker.submit(db, ['public fixture']))
            self.assertEqual([c.args[3] for c in send.call_args_list], ['queued', 'running', 'completed'])

    def test_public_fields_only(self):
        with self.assertRaises(TypeError):
            activity.activity(**self.event, query='private')
        with self.assertRaises(ValueError):
            activity.activity(**(self.event | {'model': activity.Q4}))
        self.assertEqual(activity.activity(**self.event)[0], 'cortex')

    def test_restart_does_not_duplicate_activity(self):
        for _ in range(2):
            activity.deliver(self.store, '2026-12-26', self.event)
        self.assertEqual(len(self.store.rows), 1)
        self.assertIn('cortex', self.store.session['title'])

    def test_spool_recovers_without_reembedding(self):
        for state in ('running', 'completed'):
            activity.stage_event(self.home, self.event | {'state': state})
        with patch.object(self.store, 'append_message', side_effect=OSError):
            with self.assertRaises(OSError):
                activity.flush(self.home, 'tensor', self.store)
        self.assertEqual(activity.flush(self.home, 'tensor', self.store), 2)
        self.assertEqual(activity.flush(self.home, 'tensor', self.store), 0)
        self.assertIn('running', self.store.rows[0]['content'])
        self.assertIn('completed', self.store.rows[1]['content'])
        self.assertEqual((self.home / 'embedding-events').stat().st_mode & 0o777, 0o700)

    def test_no_cross_profile(self):
        activity.stage_event(self.home, self.event)
        with self.assertRaises(ValueError):
            activity.flush(self.home, 'qubit', self.store)
        self.assertEqual(self.store.rows, [])
