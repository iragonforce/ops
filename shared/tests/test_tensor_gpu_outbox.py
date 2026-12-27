"""Fault-inject Nexus persistence and the Tensor receipt boundary."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'hermes-worker/model-providers/tensor-ssh/outbox.py'
spec = importlib.util.spec_from_file_location('fixture_outbox', SOURCE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

JOB = '654d14a0-2e57-4608-8d82-4ec7dde72958'
REMOTE = '285dfc3a-cf52-4a8a-a1d7-17f91b8fc80c'


class OutboxTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root / 'durable' / 'queue.sqlite3'
        self.outbox = module.Outbox(self.path)
        self.payload = {'gpu_submit': 'tts_wav', 'text': 'fixture'}

    def test_existing_tensor_receipt_pins_route(self):
        self.assertEqual(self.outbox.embedding_owner(JOB), 'absent')
        self.outbox.submit(JOB, 'embedding_batch', {'gpu_submit': 'embedding_batch', 'inputs': ['test']})
        self.assertEqual(module.Outbox(self.path).embedding_owner(JOB), 'tensor')

    def test_offline_restart_lost_receipt_and_saved_result(self):
        self.assertEqual(self.outbox.submit(JOB, 'tts_wav', self.payload), {'job_id': JOB, 'state': 'pending'})
        attempts = []

        def send(header, body):
            attempts.append(header)
            if len(attempts) == 1:
                raise ConnectionError('Tensor committed, reply lost')
            if 'gpu_submit' in header:
                return {'job_id': REMOTE, 'state': 'running'}
            return {'job_id': REMOTE, 'state': 'completed', 'result': {'frames': 1600}}

        self.assertFalse(self.outbox.step(send, None, now=100))
        restarted = module.Outbox(self.path)
        self.assertEqual(restarted.status(JOB)['state'], 'pending')
        self.assertTrue(restarted.step(send, None, now=120))
        self.assertEqual(attempts[0], attempts[1])
        self.assertTrue(restarted.step(send, None, now=140))
        self.assertEqual(restarted.status(JOB), {'job_id': JOB, 'state': 'completed', 'result': {'frames': 1600}})
        self.assertEqual(restarted.submit(JOB, 'tts_wav', self.payload), {'job_id': JOB, 'state': 'completed'})
        with self.assertRaises(ValueError):
            restarted.submit(JOB, 'tts_wav', self.payload | {'text': 'different'})

    def test_user_deferral_retains_payload_and_fifo_order(self):
        second = '654d14a0-2e57-4608-8d82-4ec7dde72959'
        self.outbox.submit(JOB, 'mineru_pdf', {'gpu_submit': 'mineru_pdf'}, body=b'%PDF-test')
        self.outbox.submit(second, 'tts_wav', self.payload)
        calls = []

        def send(header, body):
            calls.append((header, body))
            if len(calls) == 1:
                return {'error': 'Tensor is in USER', 'retryable': True}
            return {'job_id': REMOTE, 'state': 'pending'}

        self.assertFalse(self.outbox.step(send, None, now=100))
        self.assertFalse(self.outbox.step(send, None, now=101))
        self.assertTrue(self.outbox.step(send, None, now=120))
        self.assertEqual(calls[:2], [({'gpu_submit': 'mineru_pdf'}, b'%PDF-test')] * 2)
        self.assertTrue(self.outbox.step(send, None, now=121))
        self.assertEqual(calls[2][0], self.payload)
