"""Expose the isolated worker's bounded Qwen handoff over a local Unix socket."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import socket
import socketserver
import stat
import struct
import subprocess
import uuid

from . import MAX_WIRE, MODEL, exchange


WORKER_UID = 28081
COORDINATOR_UID = 10000
MAX_PROMPT = 8192
MAX_TOKENS = 256
BROKER_TIMEOUT = 25
STATES = {'pending', 'retry', 'running', 'completed', 'failed', 'cancelled'}
SYSTEM_PROMPT = 'Answer the supplied text task concisely using only its provided context.'


def wire(value):
    return json.dumps(value, separators=(',', ':')).encode() + b'\n'


def error(message, *, retryable=False):
    return {'error': message, 'retryable': retryable}


def is_uuid(value):
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value
    except ValueError:
        return False


def dispatch(request):
    if not isinstance(request, dict):
        return error('Expected a handoff request object')
    operation = request.get('op')
    if operation == 'submit' and set(request) == {'op', 'request_id', 'prompt'}:
        request_id, prompt = request['request_id'], request['prompt']
        if not is_uuid(request_id) or not isinstance(prompt, str):
            return error('Expected a canonical request UUID and prompt text')
        try:
            prompt_size = len(prompt.encode('utf-8'))
        except UnicodeError:
            return error('Prompt must be valid UTF-8')
        if not prompt.strip() or prompt_size > MAX_PROMPT:
            return error('Expected a nonempty prompt of at most 8192 UTF-8 bytes')
        payload = {'request_id': request_id, 'request': {
            'model': MODEL, 'max_tokens': MAX_TOKENS, 'tool_choice': 'none', 'messages': [
                {'role': 'system', 'content': SYSTEM_PROMPT},
                {'role': 'user', 'content': prompt},
            ],
        }}
    elif operation == 'result' and set(request) == {'op', 'job_id'} and is_uuid(request['job_id']):
        payload = {'job_id': request['job_id']}
    else:
        return error('Expected a submit or result request with a canonical UUID')

    try:
        reply = exchange(wire(payload), timeout=BROKER_TIMEOUT)
    except (OSError, ValueError, subprocess.SubprocessError):
        return error('Tensor broker temporarily unavailable', retryable=True)
    if 'error' in reply:
        # Failure to wake the worker can be reported after the broker commits the job.
        if reply.get('retryable') is True or reply['error'] == 'admitted chat failed':
            return error('Tensor queue temporarily unavailable', retryable=True)
        return error('Tensor broker rejected the request')
    if set(reply) == {'job_id', 'state'} and is_uuid(reply['job_id']):
        if (isinstance(reply['state'], str) and reply['state'] in STATES
                and (operation == 'submit' or reply['job_id'] == payload['job_id'])):
            return reply
    if operation == 'result':
        try:
            choice, = reply['choices']
            message = choice['message']
            answer = message['content']
            if (choice['finish_reason'] == 'stop' and not message.get('tool_calls')
                    and isinstance(answer, str) and answer.strip()):
                return {'job_id': payload['job_id'], 'state': 'completed', 'result': answer}
        except (AttributeError, KeyError, TypeError, ValueError):
            pass
    return error('Unexpected Tensor queue response')


class HandoffHandler(socketserver.StreamRequestHandler):
    timeout = 3

    def handle(self):
        credentials = self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i'))
        _, uid, _ = struct.unpack('3i', credentials)
        if uid != COORDINATOR_UID:
            return
        try:
            raw = self.rfile.readline(MAX_WIRE + 1)
            if len(raw) > MAX_WIRE or not raw.endswith(b'\n'):
                reply = error('Expected one bounded JSON line')
            else:
                try:
                    request = json.loads(raw.decode('utf-8'))
                except (UnicodeError, ValueError, RecursionError):
                    reply = error('Expected one valid UTF-8 JSON line')
                else:
                    reply = dispatch(request)
            frame = wire(reply)
            if len(frame) > MAX_WIRE:
                frame = wire(error('Tensor result exceeded the reply limit'))
            self.wfile.write(frame)
        except OSError:
            # A disconnected caller can replay the same submission or recover by job ID.
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--socket', type=Path, default=Path('/run/tensor-handoff/worker.sock'),
                        help='Path in the dedicated coordinator IPC directory')
    args = parser.parse_args()
    if os.geteuid() != WORKER_UID:
        parser.error('Run the Tensor handoff as worker UID 28081')
    path = args.socket
    os.umask(0o007)
    lock_fd = os.open(path.with_suffix('.lock'), os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(lock_fd, 'wb') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('The Tensor handoff is already running')
        try:
            info = path.lstat()
        except FileNotFoundError:
            pass
        else:
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != WORKER_UID:
                parser.error('The socket path is occupied by an unexpected file')
            path.unlink()
        with socketserver.UnixStreamServer(str(path), HandoffHandler) as server:
            path.chmod(0o660)
            try:
                server.serve_forever()
            finally:
                path.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
