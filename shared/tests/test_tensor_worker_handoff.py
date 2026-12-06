"""Exercise the worker's bounded Qwen request and result protocol."""

import importlib.util
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch


SOURCE = (Path(__file__).resolve().parents[1] /
          'hermes-worker/model-providers/tensor-ssh/__main__.py')
REQUEST_ID = '654d14a0-2e57-4608-8d82-4ec7dde72958'
JOB_ID = '285dfc3a-cf52-4a8a-a1d7-17f91b8fc80c'
PROVIDER = types.ModuleType('fixture_tensor_ssh')
PROVIDER.MODEL = 'qwen3.8-27b-iq3'
PROVIDER.MAX_WIRE = 128 * 1024
PROVIDER.exchange = None
SPEC = importlib.util.spec_from_file_location('fixture_tensor_ssh.__main__', SOURCE)
HANDOFF = importlib.util.module_from_spec(SPEC)
with patch.dict(sys.modules, {'fixture_tensor_ssh': PROVIDER}):
    SPEC.loader.exec_module(HANDOFF)


class TensorWorkerHandoffTest(unittest.TestCase):
    def test_submit_replay_uses_identical_tool_free_payload(self):
        request = {'op': 'submit', 'request_id': REQUEST_ID, 'prompt': 'fixture prompt'}
        pending = {'job_id': JOB_ID, 'state': 'pending'}
        with patch.object(HANDOFF, 'exchange', return_value=pending) as broker:
            self.assertEqual(HANDOFF.dispatch(request), pending)
            self.assertEqual(HANDOFF.dispatch(request), pending)
        self.assertEqual(broker.call_args_list[0], broker.call_args_list[1])
        payload = json.loads(broker.call_args.args[0])
        self.assertEqual(payload['request_id'], REQUEST_ID)
        self.assertEqual(payload['request']['model'], PROVIDER.MODEL)
        self.assertEqual(payload['request']['max_tokens'], 256)
        self.assertEqual(payload['request']['messages'][-1],
                         {'role': 'user', 'content': 'fixture prompt'})
        self.assertNotIn('tools', payload['request'])

    def test_invalid_input_does_not_reach_broker(self):
        with patch.object(HANDOFF, 'exchange') as broker:
            for request in (
                {'op': 'submit', 'request_id': REQUEST_ID, 'prompt': 'x', 'tools': []},
                {'op': 'submit', 'request_id': REQUEST_ID, 'prompt': 'é' * 4097},
                {'op': 'submit', 'request_id': REQUEST_ID, 'prompt': '\ud800'},
                {'op': 'result', 'job_id': '../state.db'},
                {'op': 'run', 'command': '/bin/sh'},
            ):
                with self.subTest(request=request['op']):
                    self.assertIn('error', HANDOFF.dispatch(request))
        broker.assert_not_called()

    def test_result_carries_only_answer_and_opaque_id(self):
        completion = {'choices': [{'finish_reason': 'stop', 'message': {
            'content': 'answer', 'reasoning_content': 'private reasoning',
        }}]}
        with patch.object(HANDOFF, 'exchange', return_value=completion) as broker:
            self.assertEqual(HANDOFF.dispatch({'op': 'result', 'job_id': JOB_ID}),
                             {'job_id': JOB_ID, 'state': 'completed', 'result': 'answer'})
        self.assertEqual(json.loads(broker.call_args.args[0]), {'job_id': JOB_ID})

    def test_interrupted_exchange_is_retryable_without_replaying(self):
        with patch.object(HANDOFF, 'exchange', side_effect=subprocess.TimeoutExpired([], 12)) as broker:
            reply = HANDOFF.dispatch({'op': 'result', 'job_id': JOB_ID})
        self.assertIs(reply['retryable'], True)
        broker.assert_called_once()

    def test_broker_wake_failure_keeps_submission_recoverable(self):
        request = {'op': 'submit', 'request_id': REQUEST_ID, 'prompt': 'fixture prompt'}
        with patch.object(HANDOFF, 'exchange', return_value={'error': 'admitted chat failed'}) as broker:
            self.assertIs(HANDOFF.dispatch(request)['retryable'], True)
        broker.assert_called_once()

    def set_up_snapshot(self, files):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        snapshot = root / 'snapshots' / 'fixture'
        snapshot.mkdir(parents=True)
        self.enterContext(patch.object(HANDOFF, 'SNAPSHOTS', snapshot.parent))
        self.enterContext(patch.object(HANDOFF, 'RECEIPTS', root / 'receipts'))
        for path, data in files.items():
            target = snapshot / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        req = {'snapshot': 'fixture', 'revision': 'a' * 40, 'objective': 'Audit the public source.',
               'selectors': [{'directory': 'src', 'filename': '*.txt', 'contains': 'verify'}],
               'deliverable': 'A cited finding.', 'acceptance': 'Describe the actual fixture.'}
        (snapshot / 'manifest.json').write_text(json.dumps({
            'revision': req['revision'],
            'files': {p: hashlib.sha256(data).hexdigest() for p, data in files.items()},
        }))
        return snapshot, {'op': 'source', 'source': req}

    def test_source_resolution_replay_and_fresh_result(self):
        _, req = self.set_up_snapshot({'src/a.txt': b'header\nverify input\nend\n', 'unselected.txt': b'skipped'})
        completion = {'choices': [{'finish_reason': 'stop', 'message': {'content': 'Checks input [S1].'}}],
                      'usage': {'prompt_tokens': 8, 'completion_tokens': 4, 'total_tokens': 12}}
        with patch.object(HANDOFF, 'exchange', return_value={'job_id': JOB_ID, 'state': 'pending'}) as first:
            self.assertEqual(HANDOFF.dispatch(req)['job_id'], JOB_ID)
            self.assertEqual(HANDOFF.dispatch(req)['job_id'], JOB_ID)
            self.assertEqual(first.call_args_list[0], first.call_args_list[1])
            payload = json.loads(first.call_args.args[0])
            self.assertIn('2: verify input', payload['request']['messages'][1]['content'])
            self.assertNotIn('tools', payload['request'])
        with patch.object(HANDOFF, 'exchange', return_value=completion) as restarted:
            reply = HANDOFF.dispatch({'op': 'result', 'job_id': JOB_ID})
            self.assertIn('2: verify input', reply['result'])
            self.assertIn('1 approved files not represented', reply['result'])
            self.assertIn('"total_tokens": 12', reply['result'])
            self.assertEqual(json.loads(restarted.call_args.args[0]), {'job_id': JOB_ID})
            completion['choices'][0]['message']['content'] = 'Outside scope [S2].'
            self.assertIn('out-of-scope', HANDOFF.dispatch({'op': 'result', 'job_id': JOB_ID})['error'])

    def test_rejects_revision_escape_symlinks_and_changed_evidence(self):
        snapshot, req = self.set_up_snapshot({'src/a.txt': b'verify original'})
        with patch.object(HANDOFF, 'exchange') as broker:
            for spec in ({'revision': 'b' * 40}, {'snapshot': '../outside'},
                         {'selectors': [{'directory': '../outside'}]},
                         {'selectors': [{'directory': '.git'}]},
                         {'selectors': [{'filename': 'credentials.json'}]}):
                self.assertIn('error', HANDOFF.dispatch({**req, 'source': {**req['source'], **spec}}))
            original = snapshot / 'src/a.txt'
            original.write_text('verify edited')
            self.assertIn('integrity', HANDOFF.dispatch(req)['error'])
            original.unlink()
            original.symlink_to(snapshot / 'manifest.json')
            self.assertIn('error', HANDOFF.dispatch(req))
            broker.assert_not_called()

    def test_oversized_evidence_stops_or_reports_a_gap(self):
        _, req = self.set_up_snapshot({
            'src/a.txt': b'verify ' + b'x' * 9000, 'src/b.txt': b'verify bounded',
            'src/huge.txt': b'x' * (HANDOFF.MAX_SOURCE_FILE + 1),
        })
        with patch.object(HANDOFF, 'exchange', return_value={'job_id': JOB_ID, 'state': 'pending'}) as broker:
            req['source']['selectors'][0]['filename'] = 'a.txt'
            self.assertIn('budget exhausted', HANDOFF.dispatch(req)['error'])
            req['source']['selectors'][0]['filename'] = 'huge.txt'
            self.assertIn('exceeds', HANDOFF.dispatch(req)['error'])
            broker.assert_not_called()
            req['source']['selectors'][0]['filename'] = '?.txt'
            self.assertEqual(HANDOFF.dispatch(req)['job_id'], JOB_ID)
            payload = json.loads(broker.call_args.args[0])
            prompt = payload['request']['messages'][1]['content']
            self.assertIn('budget exhausted', prompt)
            self.assertIn('verify bounded', prompt)
            self.assertLessEqual(len(prompt.encode()), HANDOFF.MAX_PROMPT)


if __name__ == '__main__':
    unittest.main()
