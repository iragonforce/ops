"""Fixed-host admission and durable single-owner receipts for Qwen FP16 batches."""
from contextlib import contextmanager
import fcntl
import os
import tempfile
import time
import uuid
from tensor_gpu_embedding import read_private
import json
import math
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from tensor_gpu_embedding import (MODEL, REVISION, MAX_WIRE_BYTES, MAX_RESULT_BYTES,
                                  canonical, digest, validate_vectors)

PIN = "ac75e0ba7be9ca0405166252fd768b33308bb0fbcf425a661819b016e4efb051"
WEIGHTS = 15141157178


def capacity(available, peak):
    return type(available) is int and type(peak) is int and peak >= WEIGHTS and available >= peak + (3 << 30)


def lan_ok(address, direct, pinned):
    return address in ('192.168.1.4', '192.168.1.5') and direct is True and pinned is True


def hid_idle(raw):
    import plistlib
    devices = plistlib.loads(raw)
    if not isinstance(devices, list) or len(devices) != 1 or not isinstance(devices[0], dict):
        return None
    value = devices[0].get('HIDIdleTime')
    return value // 1000000000 if type(value) is int and value >= 0 else None

def mac_ok(idle, ac, thermal, available, peak):
    return (type(idle) is int and idle >= 300 and ac is True and thermal is True and capacity(available, peak))


def checked(vectors, count):
    validate_vectors(vectors, count)
    if any(not 0 < math.hypot(*v) < math.inf for v in vectors):
        raise ValueError('invalid vector norm')
    return vectors


def choose_route(tensor_state, qubit_ready, nexus_ready, *, owner=None):
    if owner is not None:
        if owner not in ('tensor', 'qubit', 'nexus_cpu'):
            raise ValueError('unrecognized route owner')
        return owner
    if tensor_state == 'IDLE':
        return 'tensor'
    if qubit_ready is True:
        return 'qubit'
    return 'nexus_cpu' if nexus_ready is True else 'pending'


def envelope(job_id, inputs, stage):
    if (not isinstance(job_id, str) or str(uuid.UUID(job_id)) != job_id or
            stage not in ('index', 'verify', 'backfill', 'query') or len(canonical(inputs)) > MAX_WIRE_BYTES):
        raise ValueError('invalid embedding request')
    return dict(job_id=job_id, revision=REVISION, digest=digest(inputs), stage=stage, inputs=inputs)


@contextmanager
def locked(folder, name):
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.geteuid() or folder.stat().st_mode & 0o077:
        raise ValueError('unsafe receipt directory')
    fd = os.open(folder / (name + '.lock'), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def save(folder, name, value):
    data = json.dumps(value, allow_nan=False, separators=(',', ':')).encode()
    if len(data) > MAX_RESULT_BYTES:
        raise ValueError('oversized receipt')
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, folder / name)
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def route(folder, data, prior, tensor_state, qubit_ready, nexus_ready, send):
    job = data['job_id']
    if data != envelope(job, data['inputs'], data['stage']):
        raise ValueError('invalid batch')
    name = job + '.json'
    pending = {'job_id': job, 'state': 'pending'}
    with locked(folder, job):
        if (folder / name).exists():
            row = json.loads(read_private(folder, name))
            if row['input_digest'] != data['digest'] or row['revision'] != REVISION or row['job_id'] != job:
                raise ValueError('conflicting embedding request')
            owner = choose_route(None, False, False, owner=row['owner'])
            if prior == 'conflict' or (prior == 'tensor' and owner != 'tensor'):
                raise ValueError('conflicting embedding owner')
            if owner != 'tensor' and prior != 'absent':
                return pending
            message = {'job_id': job}
        else:
            if prior not in ('absent', 'tensor'):
                return pending
            owner = choose_route(tensor_state, qubit_ready, nexus_ready, owner='tensor' if prior == 'tensor' else None)
            if owner == 'pending':
                return pending
            row = dict(job_id=job, input_digest=data['digest'], revision=REVISION, stage=data['stage'],
                       owner=owner, attempt=1, remote_id=None, state='dispatching', updated_at=int(time.time()))
            save(folder, name, row)
            message = {'job_id': job} if prior == 'tensor' else data
        try:
            reply = send(owner, message)
            if reply.get('job_id') != job or reply.get('state') not in ('pending','running','retry','completed','failed'):
                raise ValueError('invalid worker receipt')
            if reply['state'] == 'completed':
                result = reply['result']
                if result['revision'] != REVISION or result['digest'] != data['digest']:
                    raise ValueError('different embedding result')
                checked(result['vectors'], len(data['inputs']))
        except Exception:
            save(folder, name, dict(row, state='unknown', updated_at=int(time.time())))
            raise
        save(folder, name, dict(row, state=reply['state'], remote_id=job, updated_at=int(time.time())))
        return reply


def tensor_admission():
    """Coordinator-only status probe. No user data or command supplied by a caller."""
    import subprocess
    try:
        result = subprocess.run(['/usr/bin/ssh', '-T', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                                 '-o', 'ConnectTimeout=4', 'tensor', '/usr/bin/python3', '-B',
                                 '.local/share/tensor-gpu/tensor_gpu_embedding.py', 'gpu-state'],
                                stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=8)
    except (OSError, subprocess.SubprocessError):
        return 'UNKNOWN'
    return {b'IDLE': 'IDLE', b'USER': 'USER', b'ACTIVE': 'ACTIVE'}.get(result.stdout.strip(), 'UNKNOWN')


def coordinated(state, job, inputs, stage, broker):
    """Reserve before dispatch. Only qualified transports can be enabled here."""
    data = envelope(job, inputs, stage)
    receipt = broker({'op': 'embedding-owner', 'job_id': job})
    if receipt.get('job_id') != job or receipt.get('owner') not in ('absent', 'tensor'):
        raise ValueError('embedding ownership unavailable')
    prior = receipt['owner']
    status = tensor_admission() if prior == 'absent' else 'UNKNOWN'

    def send(owner, message):
        if owner != 'tensor':
            raise ValueError('unqualified embedding transport')
        if prior == 'absent':
            if status != 'IDLE':
                return {'job_id': job, 'state': 'pending'}
            # An authenticated absence allows replay of the same UUID only to its pinned owner.
            ack = broker({'op': 'gpu-submit', 'request_id': job, 'kind': 'embedding_batch', 'inputs': inputs})
            if ack.get('job_id') != job:
                raise ValueError('invalid Tensor acknowledgement')
        return broker({'op': 'result', 'job_id': job})

    # No qualified Mac identity or separate FP16 CPU provider yet. Do not reuse the Q4 query path.
    return route(state / 'embedding-routes', data, prior, status, False, False, send)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def ollama_vectors(inputs, *, endpoint, timeout, cpu):
    if endpoint not in {'http://127.0.0.1:11434', 'http://qdrant-writer-embedding:11434'}:
        raise ValueError('unapproved endpoint')
    if len(canonical(inputs)) > MAX_WIRE_BYTES:
        raise ValueError('oversized batch')
    client = build_opener(ProxyHandler({}), NoRedirect())
    def call(path, data=None):
        body = None if data is None else json.dumps(data, allow_nan=False).encode()
        req = Request(endpoint + path, data=body, headers={'Content-Type': 'application/json'})
        with client.open(req, timeout=timeout) as response:
            if response.geturl() != endpoint + path:
                raise ValueError('unexpected endpoint')
            raw = response.read(MAX_RESULT_BYTES + 1)
        if len(raw) > MAX_RESULT_BYTES:
            raise ValueError('oversized response')
        return json.loads(raw)
    if not any(m['name'] == MODEL and m['digest'] == PIN for m in call('/api/tags')['models']):
        raise ValueError('unapproved artifact')
    options = {'num_ctx': 8192}
    if cpu:
        options.update(num_gpu=0, num_thread=4)
    result = call('/api/embed', {'model': MODEL, 'input': inputs, 'truncate': False,
                                 'keep_alive': 0, 'options': options})
    vectors = result['embeddings']
    checked(vectors, len(inputs))
    return {'revision': REVISION, 'digest': digest(inputs), 'vectors': vectors}
