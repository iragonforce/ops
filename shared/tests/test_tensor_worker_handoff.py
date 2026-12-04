"""Exercise the worker's bounded Qwen request and result protocol."""

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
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


if __name__ == '__main__':
    unittest.main()
