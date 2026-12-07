"""Exercise coordinator scoping, bounded dispatch, fallback, and receipt recovery."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / 'hermes/context-efficiency/local_intelligence.py'
SPEC = importlib.util.spec_from_file_location('local_intelligence', SOURCE)
LOCAL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(LOCAL)

JOB = '285dfc3a-cf52-4a8a-a1d7-17f91b8fc80c'
POINT = '654d14a0-2e57-4608-8d82-4ec7dde72958'
REV = 'a' * 40


class LocalIntelligenceTest(unittest.TestCase):
    def test_scoped_mcp_and_validated_result(self):
        record = {'id': POINT, 'path': 'docs/current/gpu.md', 'start': 4, 'end': 5,
                  'revision': REV, 'authority': 'git_document', 'text': 'Tensor GPU FIFO admission'}
        calls = []

        def mcp(server, tool, args, timeout):
            calls.append((server, tool, args))
            return {'ok': True, 'structuredContent': {'status': 'ok', 'records': [record]}}

        result = {'findings': [{'text': 'Admission is documented.', 'citations': ['S1']}],
                  'coverage_gaps': [], 'artifact': None, 'citations': {'S1': 'verified reference'}}
        with patch.object(LOCAL, 'exchange', side_effect=[
            {'job_id': JOB, 'state': 'running'}, {'job_id': JOB, 'state': 'completed', 'result': result}
        ]) as exchange:
            report = LOCAL.run({'operation': 'knowledge', 'question': 'Explain GPU admission',
                                'project': 'ops', 'host': 'tensor', 'component': 'gpu'}, mcp)
        self.assertEqual(report['state'], 'completed')
        self.assertEqual(calls[0][0:2], ('qdrant_memory', 'knowledge_search'))
        self.assertEqual(calls[0][2]['scope'], {'project': 'ops', 'host': 'tensor', 'component': 'gpu',
                                               'history': True})
        payload = exchange.call_args_list[0].args[0]
        self.assertEqual(payload['op'], 'intelligence')
        self.assertEqual(payload['evidence'][0]['text'], record['text'])
        self.assertIn(POINT, payload['evidence'][0]['reference'])
        self.assertFalse(report['trusted'])

    def test_unavailable_queue_and_fresh_recovery_do_not_resubmit(self):
        payload = {'operation': 'verify', 'job_id': JOB}
        with patch.object(LOCAL, 'exchange', return_value={'job_id': JOB, 'state': 'pending'}) as exchange:
            report = LOCAL.run(payload, None)
        self.assertEqual(report['job_id'], JOB)
        self.assertEqual(report['state'], 'pending')
        exchange.assert_called_once()
        self.assertEqual(exchange.call_args.args[0], {'op': 'result', 'job_id': JOB})
        with patch.object(LOCAL, 'exchange', side_effect=TimeoutError):
            self.assertEqual(LOCAL.run(payload, None)['state'], 'unavailable')

    def test_secret_path_and_sensitive_text_are_rejected(self):
        with self.assertRaises(ValueError):
            LOCAL.safe_path('docs/../.env')
        with self.assertRaises(ValueError):
            LOCAL.safe_path('docs/credentials.txt')
        with self.assertRaises(ValueError):
            LOCAL.safe_text('Authorization: Bearer abcdefghijklmnop')
        with self.assertRaises(ValueError):
            LOCAL.safe_text('settings = {"api_key": "fixture-sensitive-content"}')
        with self.assertRaises(ValueError):
            LOCAL.safe_text('hidden\x00line')

    def test_regex_source_is_readable_and_real_key_headers_are_rejected(self):
        pattern = r"r'-----BEGIN [A-Z ]*PRIVATE KEY-----'"
        self.assertEqual(LOCAL.safe_text(pattern), pattern)
        for label in ('PRIVATE KEY', 'OPENSSH PRIVATE KEY', 'RSA PRIVATE KEY'):
            with self.assertRaises(ValueError):
                LOCAL.safe_text(f'-----BEGIN {label}-----\nfixture\n-----END {label}-----')

    def test_approved_artifacts_require_digest_and_reject_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'test.log').write_text('test result\n')
            (root / 'link.log').symlink_to(root / 'test.log')
            (root / 'test.log').chmod(0o600)
            digest = LOCAL.sha256(b'test result\n').hexdigest()
            with patch.object(LOCAL, 'ARTIFACTS', root):
                self.assertIn('test result', LOCAL.read_artifact({'artifact': 'test.log', 'sha256': digest})['text'])
                for handle in ('link.log', '../../test.log'):
                    with self.assertRaises((ValueError, OSError)):
                        LOCAL.read_artifact({'artifact': handle, 'sha256': digest})

    def test_verify_with_unavailable_artifacts_skips_unrelated_retrieval(self):
        args = {'operation': 'verify', 'question': 'Compare the captures', 'project': 'ops',
                'sources': [{'artifact': 'before.log', 'role': 'before', 'sha256': 'a' * 64}]}
        with patch.object(LOCAL, 'read_artifact', side_effect=PermissionError), \
                patch.object(LOCAL, 'retrieve', return_value=([], [])) as retrieve, patch.object(LOCAL, 'exchange') as exchange:
            report = LOCAL.run(args, None)
        retrieve.assert_not_called()
        exchange.assert_not_called()
        self.assertEqual(report['state'], 'no_evidence')
        self.assertIn('No complete before/after evidence pair', report['coverage_gaps'])

    def test_retrieval_failure_falls_back_without_dispatch_when_no_evidence(self):
        def failed_mcp(*args, **kwargs):
            raise TimeoutError
        with patch.object(LOCAL, 'exchange') as exchange:
            result = LOCAL.run({'operation': 'knowledge', 'question': 'Find evidence', 'project': 'ops'}, failed_mcp)
        exchange.assert_not_called()
        self.assertEqual(result['state'], 'no_evidence')
        self.assertTrue(result['coverage_gaps'])
