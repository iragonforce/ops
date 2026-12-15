#!/usr/bin/env python3
"""Synthetic-only tests for Tensor GPU queue Stage 1. No GPU/systemd access."""

import importlib.util
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/tensor-gpu-queue.py'
spec = importlib.util.spec_from_file_location('tensor_gpu_queue', SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class QueueTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'private'
        self.root.mkdir(mode=0o700)
        self.path = self.root / 'queue.sqlite3'
        self.q = mod.Queue(self.path)
        self.addCleanup(lambda: self.q.close())

    def test_batch_30_survives_restart_and_completes_in_order(self):
        names = [f'fixture-{i:04d}' for i in range(1,31)]
        result = self.q.submit_batch(names, now=100)
        self.assertEqual(30, sum(created for _,created in result))
        self.q.close()
        self.q = mod.Queue(self.path)
        seen = []
        for i in range(30):
            row = self.q.claim('idle', 'worker-a', now=101+i)
            self.assertEqual(names[i], row['source'])
            self.assertEqual('completed', self.q.finish(row['id'], 'worker-a', now=101+i))
            seen.append(row['id'])
        self.assertEqual([r[0] for r in result], seen)
        self.assertEqual(30, self.q.summary()['counts']['completed'])
        self.assertIsNone(self.q.claim('idle','worker-b',now=200))
        self.assertEqual(0, sum(created for _, created in self.q.submit_batch(names,now=201)))

    def test_typed_receipts_and_journal_do_not_include_private_tokens(self):
        job, _ = self.q.submit_typed('tts_wav', 'v1', 'a' * 64, 'private-input', now=100)
        with patch.object(mod.syslog, 'openlog'), patch.object(mod.syslog, 'syslog') as journal:
            row = self.q.claim('idle', 'w', now=101, kinds=('tts_wav',))
            self.q.finish(job, 'w', now=102, attempt=row['attempt'],
                          lease_token=row['lease_token'], result_ref='private-output')
        self.assertEqual([f'event=gpu-job kind=tts_wav id={job} state={state} attempt=1'
                          for state in ('running', 'completed')],
                         [call.args[1] for call in journal.call_args_list])
        receipt, = self.q.list_jobs(kind='tts_wav')
        self.assertEqual(receipt['updated_at'], '1970-01-01T00:01:42.000Z')
        self.assertNotIn('private-', repr(receipt))
        self.assertEqual(self.q.list_jobs(kind='mineru_pdf'), [])

    def test_priority_desc_fifo_within_priority(self):
        self.q.submit('low-a', priority=-1, now=10)
        self.q.submit('high-a', priority=3, now=10)
        self.q.submit('high-b', priority=3, now=10)
        self.q.submit('low-b', priority=-1, now=10)
        self.assertEqual(['high-a','high-b','low-a','low-b'],
            [self.q.claim('idle','w',now=11)['source'] for _ in range(4)])

    def test_unknown_and_active_activity_veto_all_claims(self):
        self.q.submit('one', now=10)
        self.assertIsNone(self.q.claim('unknown','w',now=11))
        self.assertIsNone(self.q.claim('active','w',now=11))
        self.assertEqual(self.q.summary()['counts']['pending'], 1)
        self.assertEqual('one', self.q.claim('idle','w',now=11)['source'])

    def test_production_fifo_preserves_running_delayed_and_unsupported_head(self):
        first, _ = self.q.submit_typed('embedding_batch', 'v1', 'a' * 64, 'first',
                                       priority=-1, now=10)
        pdf, _ = self.q.submit_typed('mineru_pdf', 'v1', 'b' * 64, 'pdf', now=11)
        last, _ = self.q.submit_typed('embedding_batch', 'v1', 'c' * 64, 'last',
                                      priority=20, now=12)

        def claim(activity):
            return self.q.claim(activity, 'worker', now=15,
                                kinds=('embedding_batch',), fifo=True)

        self.assertIsNone(claim('active'))
        active = claim('idle')
        self.assertEqual(first, active['id'])
        self.assertIsNone(claim('idle'))
        self.assertEqual('retry', self.q.finish(first, 'worker', now=16, error='retry',
                                                attempt=active['attempt'],
                                                lease_token=active['lease_token']))
        self.assertIsNone(self.q.claim('idle', 'worker', now=17,
                                       kinds=('embedding_batch',), fifo=True))
        self.assertEqual('cancelled', self.q.transition(first, 'cancel', now=17))
        self.assertIsNone(self.q.claim('idle', 'worker', now=17,
                                       kinds=('embedding_batch',), fifo=True))
        self.assertEqual(pdf, self.q.fifo_head()['id'])
        self.assertEqual('cancelled', self.q.transition(pdf, 'cancel', now=17))
        self.assertEqual(last, self.q.claim('idle', 'worker', now=17,
                                           kinds=('embedding_batch',), fifo=True)['id'])

    def test_v2_migration_preserves_fenced_claim_and_admits_qwen_in_fifo(self):
        first, _ = self.q.submit_typed('embedding_batch', 'v1', 'a' * 64, 'embed', now=10)
        claim = self.q.claim('idle', 'embedder', now=11, kinds=('embedding_batch',), fifo=True)
        # Recreate schema 2, whose only layout difference is the kind constraint.
        dump = '\n'.join(self.q.db.iterdump()).replace(",'qwen_chat','tts_wav'", "")
        self.q.close()
        self.path.unlink()
        self.path.touch(mode=0o600)
        with sqlite3.connect(self.path) as connection:
            connection.executescript(dump)
            connection.execute('PRAGMA user_version=2')

        self.q = mod.Queue(self.path)
        qwen, _ = self.q.submit_typed('qwen_chat', 'v1', 'b' * 64, 'chat', now=12)
        self.assertIsNone(self.q.claim('idle', 'chat-worker', now=12,
                                       kinds=('qwen_chat',), fifo=True))
        self.q.finish(first, 'embedder', now=13, attempt=claim['attempt'],
                      lease_token=claim['lease_token'], result_ref='vectors')
        self.assertIsNone(self.q.claim('active', 'chat-worker', now=14,
                                       kinds=('qwen_chat',), fifo=True))
        self.assertEqual(qwen, self.q.claim('idle', 'chat-worker', now=15,
                                           kinds=('qwen_chat',), fifo=True)['id'])
        with sqlite3.connect(self.path) as connection:
            self.assertEqual('ok', connection.execute('PRAGMA integrity_check').fetchone()[0])

    def test_pause_prevents_new_jobs_and_does_not_abort_running(self):
        self.q.submit('one', now=10)
        self.q.submit('two', now=10)
        first = self.q.claim('idle','worker',now=11)
        self.q.set_paused(True)
        self.assertTrue(self.q.paused())
        self.assertIsNone(self.q.claim('idle','worker',now=12))
        self.assertEqual('completed', self.q.finish(first['id'], 'worker', now=12))
        self.q.close()
        self.q = mod.Queue(self.path)
        self.assertTrue(self.q.paused())
        self.q.set_paused(False)
        self.assertEqual('two', self.q.claim('idle','worker',now=13)['source'])

    def test_backoff_bounded_retries_and_manual_retry(self):
        job_id, _ = self.q.submit('retries', max_attempts=3, now=100)
        for attempt, now in enumerate((100,160,280),1):
            task = self.q.claim('idle','w',now=now)
            self.assertEqual(job_id, task['id'])
            state = self.q.finish(job_id,'w',error='synthetic failure',now=now)
            self.assertEqual('failed' if attempt==3 else 'retry', state)
            if attempt==1:
                self.assertIsNone(self.q.claim('idle','w',now=159))
            if attempt==2:
                self.assertIsNone(self.q.claim('idle','w',now=279))
        self.assertIsNone(self.q.claim('idle','w',now=999))
        self.assertEqual('pending', self.q.transition(job_id,'retry',now=1000))
        self.assertEqual('retries',self.q.claim('idle','w',now=1000)['source'])

    def test_permanent_chat_failure_advances_fifo_without_retry(self):
        job, _ = self.q.submit_typed('qwen_chat', 'v1', 'a' * 64, 'chat', now=10)
        other, _ = self.q.submit_typed('embedding_batch', 'v1', 'b' * 64, 'embed', now=11)
        claim = self.q.claim('idle', 'chat-worker', now=12, kinds=('qwen_chat',), fifo=True)
        self.assertEqual('failed', self.q.finish(
            job, 'chat-worker', now=13, error='qwen_completion_limit', retryable=False,
            attempt=claim['attempt'], lease_token=claim['lease_token'],
        ))
        self.assertEqual(other, self.q.claim(
            'idle', 'embedder', now=13, kinds=('embedding_batch',), fifo=True,
        )['id'])

    def test_stale_lease_recovery_not_assumed_successful(self):
        job_id, _ = self.q.submit('crash', now=100)
        self.q.claim('idle','dead-worker',now=100,lease_seconds=10)
        self.q.close()
        self.q = mod.Queue(self.path)
        self.assertEqual(0,self.q.recover_stale(now=109))
        self.assertEqual(1,self.q.recover_stale(now=110))
        self.assertEqual(1,self.q.summary()['counts']['retry'])
        self.assertIsNone(self.q.claim('idle','live-worker',now=169))
        self.assertEqual(job_id,self.q.claim('idle','live-worker',now=170)['id'])
        with self.assertRaises(mod.QueueError):
            self.q.finish(job_id,'dead-worker',now=171)
        self.assertEqual('completed',self.q.finish(job_id,'live-worker',now=171))

    def test_stale_last_attempt_is_failed(self):
        job_id, _ = self.q.submit('last-crash',max_attempts=1,now=100)
        self.q.claim('idle','w',now=100,lease_seconds=10)
        self.assertEqual(1,self.q.recover_stale(now=110))
        self.assertEqual('failed',self.q.db.execute('SELECT state FROM jobs WHERE id=?',(job_id,)).fetchone()[0])

    def test_cancel_protects_running_or_completed_jobs(self):
        job_id, _=self.q.submit('one',now=100)
        self.assertEqual('cancelled',self.q.transition(job_id,'cancel',now=101))
        with self.assertRaises(mod.QueueError):
            self.q.transition(job_id,'retry',now=102)
        second,_=self.q.submit('two',now=100)
        self.q.claim('idle','w',now=101)
        with self.assertRaises(mod.QueueError):
            self.q.transition(second,'cancel',now=102)
        self.q.finish(second,'w',now=103)
        with self.assertRaises(mod.QueueError):
            self.q.transition(second,'cancel',now=104)

    def test_transaction_rolls_back_entire_invalid_batch(self):
        with self.assertRaises(mod.QueueError):
            self.q.submit_batch(['good','bad\x00name'],now=10)
        self.assertEqual(self.q.summary()['total'],0)

    def test_two_sqlite_connections_claim_one_job_once(self):
        self.q.submit('shared',now=10)
        results=[]
        failures=[]
        def grab(worker):
            try:
                with mod.Queue(self.path) as connection:
                    row=connection.claim('idle',worker,now=11)
                    results.append(row)
            except Exception as exc:
                failures.append(exc)
        a=threading.Thread(target=grab,args=('a',))
        b=threading.Thread(target=grab,args=('b',))
        a.start(); b.start(); a.join(); b.join()
        self.assertEqual(failures, [])
        self.assertEqual(sum(r is not None for r in results),1)

    def test_worker_lock_rejects_second_holder(self):
        with mod.worker_lock(self.root):
            with self.assertRaises(mod.QueueError):
                with mod.worker_lock(self.root):
                    pass

    def test_private_file_permissions_and_symlink_rejection(self):
        self.assertEqual(self.root.stat().st_mode & 0o777,0o700)
        self.assertEqual(self.path.stat().st_mode & 0o777,0o600)
        link=self.root/'link.sqlite3'
        link.symlink_to(self.path)
        with self.assertRaises(mod.QueueError):
            mod.Queue(link)

    def test_cli_can_submit_and_defer_without_gpu_access(self):
        proc=subprocess.run([sys.executable,str(SCRIPT),'--db',str(self.path),
                             'submit-batch','--count','30'],text=True,capture_output=True,check=True)
        self.assertIn('"created": 30',proc.stdout)
        proc=subprocess.run([sys.executable,str(SCRIPT),'--db',str(self.path),
                             'run-synthetic','--activity','active'],text=True,capture_output=True,check=True)
        self.assertIn('"synthetic_completed": 0',proc.stdout)
        proc=subprocess.run([sys.executable,str(SCRIPT),'--db',str(self.path),
                             'run-synthetic','--activity','idle'],text=True,capture_output=True,check=True)
        self.assertIn('"synthetic_completed": 30',proc.stdout)


if __name__=='__main__':
    unittest.main(verbosity=2)
