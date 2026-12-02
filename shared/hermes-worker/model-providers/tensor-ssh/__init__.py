"""Worker-only Hermes chat client for the admitted Tensor SSH command."""

import json
import subprocess
import time

import httpx
from openai import OpenAI
from providers import register_provider
from providers.base import ProviderProfile

MODEL = 'qwen3.8-27b-iq3'
MAX_WIRE = 128 * 1024
COMMAND = 'hermes-tensor-inference'
DRAIN_WAIT = 45
# Allow the relay's 645 s socket deadline plus the pinned SSH handshake.
CHAT_TIMEOUT = 655
SSH = ['/usr/bin/ssh', '-F', '/dev/null', '-T', '-o', 'BatchMode=yes',
       '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none',
       '-o', 'StrictHostKeyChecking=yes', '-o', 'UserKnownHostsFile=/run/worker-ssh/known_hosts',
       '-o', 'GlobalKnownHostsFile=/dev/null', '-o', 'ClearAllForwardings=yes',
       '-o', 'ConnectTimeout=5', '-i', '/run/worker-ssh/key', 'hermes-infer@192.168.1.3', COMMAND]


def response(code, value):
    return httpx.Response(code, json=value)


def exchange(wire, *, timeout):
    result = subprocess.run(SSH, input=wire, capture_output=True, timeout=timeout, check=True)
    if len(result.stdout) > MAX_WIRE:
        raise ValueError('oversized reply')
    reply = json.loads(result.stdout)
    if not isinstance(reply, dict):
        raise ValueError('invalid reply')
    return reply


def wait_for_drain():
    until = time.monotonic() + DRAIN_WAIT
    while (remaining := until - time.monotonic()) > 0:
        try:
            reply = exchange(b'{"status":"ready"}\n', timeout=min(10, remaining))
            if reply == {'ready': True}:
                return True
            if reply.get('error'):
                return False
        except (OSError, ValueError, subprocess.SubprocessError):
            # systemd refuses a new connection until the previous broker exits.
            # These retries carry only the status probe, never the model request.
            pass
        time.sleep(max(0, min(3, until - time.monotonic())))
    return False


def handle(req):
    if req.method != 'POST' or req.url.path != '/v1/chat/completions':
        return response(404, {'error': {'message': 'only chat completions are supported'}})
    original = json.loads(req.content)
    request = {k: original[k] for k in ('model', 'messages', 'tools', 'tool_choice') if k in original}
    limit = original.get('max_completion_tokens') or original.get('max_tokens') or 1024
    request['max_tokens'] = min(limit, 1024)
    wire = json.dumps(request, separators=(',', ':'), allow_nan=False).encode() + b'\n'
    if len(wire) > MAX_WIRE:
        return response(400, {'error': {'message': 'worker request exceeds wire limit'}})
    if not wait_for_drain():
        return response(429, {'error': {'message': 'Tensor broker or GPU cleanup is still busy'}})
    try:
        reply = exchange(wire, timeout=CHAT_TIMEOUT)
    except (OSError, ValueError, subprocess.SubprocessError):
        return response(429, {'error': {'message': 'Tensor transport interrupted; wait for broker cleanup'}})
    if 'error' in reply:
        code = 429 if reply.get('retryable') is True else 400
        return response(code, {'error': {'message': reply['error']}})
    usage = reply['usage']
    print('Tensor broker usage:', json.dumps(usage), flush=True)
    if not original.get('stream'):
        return response(200, reply)

    # The admitted call returns a complete bounded reply. Expose its ordinary
    # OpenAI delta and usage records to Hermes when it requests streaming mode.
    choice = reply['choices'][0]
    delta = dict(choice['message'])
    if 'tool_calls' in delta:
        delta['tool_calls'] = [call | {'index': i} for i, call in enumerate(delta['tool_calls'])]
    meta = {k: reply[k] for k in ('id', 'model', 'created')}
    chunk = meta | {'object': 'chat.completion.chunk',
                    'choices': [{'index': 0, 'delta': delta, 'finish_reason': choice['finish_reason']}]}
    last = meta | {'object': 'chat.completion.chunk', 'choices': [], 'usage': usage}
    return httpx.Response(200, headers={'Content-Type': 'text/event-stream'},
                          content=f'data: {json.dumps(chunk)}\n\ndata: {json.dumps(last)}\n\ndata: [DONE]\n\n')


class TensorSSHProfile(ProviderProfile):
    def create_client(self, **_):
        return OpenAI(base_url='http://tensor-broker.invalid/v1', api_key='ssh-transport',
                      http_client=httpx.Client(transport=httpx.MockTransport(handle), trust_env=False),
                      max_retries=0)

    def fetch_models(self, **_):
        return [MODEL]


register_provider(TensorSSHProfile(name='tensor-ssh', api_mode='chat_completions',
                                  base_url='http://tensor-broker.invalid/v1',
                                  env_vars=('TENSOR_SSH_ROUTE',)))
