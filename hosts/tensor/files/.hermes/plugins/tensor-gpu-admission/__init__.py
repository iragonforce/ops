"""Tensor local llama admission; no direct model or desktop bypass.

Source: iragonforce/ops. Dependencies: sibling Git-owned tensor-gpu-queue.py,
tensor-gpu-lease.py, tensor-gpu-systemd-adapter.py and tensor-gpu-probe.py
installed under ~/.local/share/tensor-gpu. The existing systemd units remain
the only model/wallpaper supervisors. Missing or uncertain evidence denies.
"""
from __future__ import annotations

import importlib.util
import json
import logging
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from contextlib import contextmanager, nullcontext
from http.client import HTTPConnection, HTTPException

SCRIPTS = Path.home() / '.local/share/tensor-gpu'
STATE = Path.home() / '.local/state/tensor-gpu-queue'
LEASE_DB = Path.home() / '.local/state/tensor-gpu-lease/queue.sqlite3'
LOG = logging.getLogger('tensor_gpu_admission')
LLAMA_UNIT = 'hermes-llama.service'
LLAMA_MODEL = 'qwen3.8-27b-iq3'
# Existing Nexus operator SSH route, distinct from the Hermes container route.
OPERATOR_HOST = '192.168.1.2'
MAX_WIRE_BYTES = 256 * 1024
MAX_GENERATION = 1024


class OperatorError(RuntimeError):
    """Safe diagnostic that contains no request or response content."""


@contextmanager
def _stage(name):
    try:
        yield
    except Exception as exc:
        # Do not log prompts, provider exceptions, tokens, or subprocess output.
        LOG.warning('Tensor admission %s failed (%s)', name, type(exc).__name__)
        raise


def _module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    if spec is None or spec.loader is None:
        raise RuntimeError(f'Tensor GPU component unavailable: {filename}')
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _systemctl(*args: str) -> str:
    done = subprocess.run(['/usr/bin/systemctl', '--user', *args],
                          capture_output=True, text=True, timeout=90, check=True)
    return done.stdout.strip()


def _identity(lease):
    pid = os.getpid()
    stat = (Path('/proc') / str(pid) / 'stat').read_text().rsplit(')', 1)[1].split()
    return lease.OwnerIdentity(Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
                               pid, int(stat[19]))


def _wait_health():
    opener = build_opener(ProxyHandler({}))
    until = time.monotonic() + 90
    while time.monotonic() < until:
        try:
            with opener.open(Request('http://127.0.0.1:8080/health', method='GET'),
                             timeout=2) as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        time.sleep(1)
    raise RuntimeError('Admitted llama failed to become healthy')


def _stop_ollama_model(model):
    # OpenAI-compatible completions cannot set Ollama keep_alive. Never force
    # stop a model that an unguarded direct client might also be using. Wait
    # through Ollama's normal idle unload, retaining the lease if it persists.
    for _ in range(120):
        if model not in [x.get('name') for x in _ollama_metadata('/api/ps').get('models', [])]:
            return
        time.sleep(3)
    raise RuntimeError('Admitted Ollama model remains resident; GPU lease retained')


def _llama_state():
    return dict(line.split('=', 1) for line in _systemctl(
        'show', LLAMA_UNIT, '-p', 'LoadState', '-p', 'ActiveState',
        '-p', 'MainPID', '-p', 'Job', '-p', 'InvocationID').splitlines())


def _llama_stopped(state):
    return (state['LoadState'] == 'loaded' and state['ActiveState'] in ('inactive', 'failed')
            and state['MainPID'] == '0' and state['Job'] == '')


def _admitted_call(request, next_call, *, platform: str, ollama_model: str | None = None,
                   operator: bool = False, queued_jobs=None, prepare=None):
    """Run inference under the GPU lease; queued callers hold worker.lock."""
    if (queued_jobs is None) != (prepare is None) or (queued_jobs is not None and not operator):
        raise ValueError('Queued inference requires a prepare callback and operator admission')
    queue = _module('tensor_gpu_queue_runtime', 'tensor-gpu-queue.py')
    lease = _module('tensor_gpu_lease_runtime', 'tensor-gpu-lease.py')
    desktop = _module('tensor_gpu_systemd_runtime', 'tensor-gpu-systemd-adapter.py')
    # Opening the existing queue creates its protected directory. The existing
    # worker.lock serializes interactive calls with admitted embedding/PDF work.
    jobs_context = queue.Queue(STATE / 'queue.sqlite3') if queued_jobs is None else nullcontext(queued_jobs)
    lock = queue.worker_lock(STATE, wait=not operator) if queued_jobs is None else nullcontext()
    with jobs_context as jobs:
        with lock:
            with lease.LeaseManager(LEASE_DB, desktop.TensorSleepAwareBackend(),
                                    require_identity=True) as manager:
                # A CLI request is explicit foreground use. Remote/background
                # work needs the existing visual-standby marker; not a guess
                # from a systemd active state or absence of Ollama models.
                foreground = platform == 'cli'
                activity = ('idle' if Path('/run/user/1000/tensor-visual-standby.json').exists()
                            else 'active')
                with _stage('acquire'):
                    if operator:
                        standby = subprocess.run(
                            [str(Path.home() / '.local/bin/hibernate'), 'status'],
                            capture_output=True, text=True, check=True, timeout=5)
                        if standby.stdout.strip() != 'visual standby' or activity != 'idle':
                            raise OperatorError('Tensor is outside visual standby')
                        if jobs.paused() or (queued_jobs is None and jobs.db.execute(
                                "SELECT 1 FROM jobs WHERE state IN ('pending','retry','running') LIMIT 1"
                        ).fetchone()):
                            raise OperatorError('GPU queue paused or has unfinished work')
                        lease_status = manager.status()
                        if (lease_status['mode'] != 'normal' or lease_status['leases']
                                or not _llama_stopped(_llama_state())):
                            raise OperatorError('Existing GPU owner or llama service activity')
                    token = manager.acquire('operator-one-shot' if operator else 'hermes-local',
                                            'ollama:' + ollama_model if ollama_model else LLAMA_MODEL,
                                            activity=activity, foreground=foreground,
                                            identity=_identity(lease))
                invocation = None
                try:
                    if prepare is not None and not prepare():
                        return None
                    with _stage('startup'):
                        if not ollama_model:
                            if operator:
                                if not _llama_stopped(_llama_state()):
                                    raise OperatorError('llama ownership changed before startup')
                                _systemctl('start', LLAMA_UNIT)
                                state = _llama_state()
                                if state['ActiveState'] != 'active' or not state['InvocationID']:
                                    raise OperatorError('Could not establish llama invocation ownership')
                                invocation = state['InvocationID']
                            else:
                                state = _systemctl('show', LLAMA_UNIT, '--property=ActiveState', '--value')
                                if state not in ('active', 'inactive', 'failed'):
                                    raise RuntimeError('Unverified llama service state')
                                if state != 'active':
                                    _systemctl('start', LLAMA_UNIT)
                            _wait_health()
                        manager.enforce()
                    with _stage('provider'):
                        return next_call(request)
                finally:
                    # Do not restore wallpaper until systemd has actually
                    # released GPU model memory. On a failed stop the durable
                    # lease remains reserved for explicit recovery.
                    with _stage('cleanup'):
                        if ollama_model:
                            _stop_ollama_model(ollama_model)
                        elif operator:
                            state = _llama_state()
                            if not _llama_stopped(state):
                                if not invocation or state['InvocationID'] != invocation:
                                    raise OperatorError('llama ownership uncertain; GPU lease retained')
                                _systemctl('stop', LLAMA_UNIT)
                                if not _llama_stopped(_llama_state()):
                                    raise OperatorError('llama shutdown unconfirmed; GPU lease retained')
                        else:
                            _systemctl('stop', LLAMA_UNIT)
                        released = manager.release(token)
                        if operator and released != 'normal':
                            raise OperatorError('GPU lifecycle did not return to normal')


def llm_execution(*, request, next_call, provider='', base_url='', platform='', model='', **_):
    url = urlsplit(str(base_url or ''))
    local = (url.scheme == 'http' and url.hostname in ('127.0.0.1', 'localhost')
             and url.path.rstrip('/') == '/v1')
    if not local or provider not in ('custom', 'ollama') or url.port not in (8080, 11434):
        return next_call(request)
    if url.port == 8080:
        return _admitted_call(request, next_call, platform=platform)
    name = str(model or (request.get('model') if isinstance(request, dict) else '')).removeprefix('ollama/')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}', name):
        raise ValueError('Invalid local Ollama model')
    if name not in [x.get('name') for x in _ollama_metadata('/api/tags').get('models', [])]:
        raise ValueError('Model is not installed on Tensor')
    return _admitted_call(request, next_call, platform=platform, ollama_model=name)


setattr(llm_execution, 'tensor_gpu_admission_policy', True)


def _ollama_metadata(endpoint):
    opener = build_opener(ProxyHandler({}))
    with opener.open(f'http://127.0.0.1:11434{endpoint}', timeout=3) as response:
        return json.loads(response.read(65537))


def tensor_gpu_status(_args, **_):
    """Read fixed local status commands only; never probe llama /slots."""
    try:
        gpu = subprocess.run(['/usr/bin/nvidia-smi', '--query-gpu=memory.used,memory.free,utilization.gpu',
                              '--format=csv,noheader,nounits'], capture_output=True, text=True,
                             timeout=4, check=True).stdout.strip()
        models = [x.get('name', '') for x in _ollama_metadata('/api/ps').get('models', [])]
        return json.dumps({'gpu_used_free_utilization': gpu[:100],
                           'llama': _systemctl('show', 'hermes-llama.service',
                                               '--property=ActiveState', '--value'),
                           'wallpaper': _systemctl('show', 'wallpaper-engine-sync.service',
                                                   '--property=ActiveState', '--value'),
                           'visual_standby': Path('/run/user/1000/tensor-visual-standby.json').exists(),
                           'ollama_resident': models[:16]})
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return f'Tensor status unavailable ({type(exc).__name__})'


def tensor_local_models(_args, **_):
    """List only the local Ollama catalog; no hosted model/API probe."""
    try:
        return json.dumps([x.get('name', '') for x in _ollama_metadata('/api/tags').get('models', [])][:100])
    except (OSError, ValueError) as exc:
        return f'Local model catalog unavailable ({type(exc).__name__})'


def register(ctx):
    ctx.register_middleware('llm_execution', llm_execution)
    params = {'type': 'object', 'properties': {}, 'additionalProperties': False}
    for name, description, handler in (
        ('tensor_gpu_status', 'Read-only local GPU, llama, wallpaper and visual-standby status.', tensor_gpu_status),
        ('tensor_local_models', 'List model names from this Tensor host\'s Ollama only.', tensor_local_models),
    ):
        ctx.register_tool(name=name, toolset='tensor_readonly', handler=handler,
                          schema={'name': name, 'description': description, 'parameters': params})


def _require_operator():
    if os.geteuid() == 0 or os.geteuid() != Path(__file__).stat().st_uid:
        raise OperatorError('Use the existing Nexus operator SSH login')
    # Use the kernel-assigned scope instead of caller-supplied SSH variables.
    scope = re.search(r'/session-(\d+)\.scope(?:/|$)', Path('/proc/self/cgroup').read_text())
    if not scope:
        raise OperatorError('Use the existing Nexus operator SSH login')
    session = subprocess.run(
        ['/usr/bin/loginctl', 'show-session', scope[1], '-p', 'Service', '-p', 'Remote',
         '-p', 'RemoteHost', '-p', 'User'],
        capture_output=True, text=True, timeout=5, check=True)
    if set(session.stdout.splitlines()) != {
            'Service=sshd', 'Remote=yes', f'RemoteHost={OPERATOR_HOST}', f'User={os.geteuid()}'}:
        raise OperatorError('Use the existing Nexus operator SSH login')


def _completion_request(raw):
    if len(raw) > MAX_WIRE_BYTES:
        raise OperatorError('Input exceeds size limit')
    request = json.loads(raw)
    if not isinstance(request, dict) or set(request) != {'prompt', 'max_tokens', 'schema'}:
        raise OperatorError('Expected prompt, max_tokens and schema')
    prompt, limit, schema = request['prompt'], request['max_tokens'], request['schema']
    if not isinstance(prompt, str) or not prompt.strip():
        raise OperatorError('Expected a nonempty prompt')
    if type(limit) is not int or not 1 <= limit <= MAX_GENERATION:
        raise OperatorError('max_tokens must be between 1 and 1024')
    if not isinstance(schema, dict) or schema.get('type') != 'object':
        raise OperatorError('Expected an object JSON schema')
    return {
        'model': LLAMA_MODEL, 'messages': [{'role': 'user', 'content': prompt}],
        'stream': False, 'max_tokens': limit, 'chat_template_kwargs': {'enable_thinking': False},
        'response_format': {
            'type': 'json_schema',
            'json_schema': {'name': 'extraction', 'strict': True, 'schema': schema},
        },
    }


def _post_completion(request):
    connection = HTTPConnection('127.0.0.1', 8080, timeout=240)
    try:
        connection.request('POST', '/v1/chat/completions',
                           body=json.dumps(request, allow_nan=False).encode(),
                           headers={'Content-Type': 'application/json'})
        with connection.getresponse() as response:
            if response.status != 200:
                raise OperatorError(f'Local completion rejected (HTTP {response.status})')
            raw = response.read(MAX_WIRE_BYTES + 1)
    finally:
        connection.close()
    if len(raw) > MAX_WIRE_BYTES:
        raise OperatorError('Completion exceeds size limit')
    reply = json.loads(raw)
    if not isinstance(reply, dict) or reply.get('model') != LLAMA_MODEL:
        raise OperatorError('Invalid completion or unexpected model')
    choices = reply.get('choices')
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        raise OperatorError('Expected exactly one completion')
    choice = choices[0]
    if choice.get('finish_reason') != 'stop':
        raise OperatorError('Completion did not finish normally; output rejected')
    message = choice.get('message')
    if not isinstance(message, dict) or not isinstance(message.get('content'), str):
        raise OperatorError('Missing completion content')
    if not isinstance(json.loads(message['content']), dict):
        raise OperatorError('Completion content is not a JSON object')
    usage = reply.get('usage')
    keys = ('prompt_tokens', 'completion_tokens', 'total_tokens')
    if not isinstance(usage, dict) or any(type(usage.get(k)) is not int or usage[k] < 0 for k in keys):
        raise OperatorError('Incomplete token usage')
    prompt, completion, total = (usage[k] for k in keys)
    if not 1 <= completion <= request['max_tokens'] or total != prompt + completion:
        raise OperatorError('Invalid token usage')
    return reply


def _one_shot():
    cancelled = False
    in_request = False

    def interrupt(_number, _frame):
        nonlocal cancelled
        if not cancelled:
            cancelled = True
            if in_request:
                raise OperatorError('Request interrupted')

    def deadline(_number, _frame):
        raise OperatorError('Local completion exceeded its time limit')

    def post(request):
        nonlocal in_request
        in_request = True
        try:
            if cancelled:
                raise OperatorError('Request interrupted')
            signal.alarm(240)
            return _post_completion(request)
        finally:
            in_request = False
            signal.alarm(0)

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, interrupt)
    signal.signal(signal.SIGALRM, deadline)
    try:
        _require_operator()
        try:
            request = _completion_request(sys.stdin.buffer.read(MAX_WIRE_BYTES + 1))
        except (ValueError, RecursionError):
            raise OperatorError('Invalid request JSON') from None
        if cancelled:
            raise OperatorError('Request interrupted')
        result = _admitted_call(request, post, platform='operator', operator=True)
        if cancelled:
            raise OperatorError('Request interrupted')
        print(json.dumps(result, allow_nan=False))
    except OperatorError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (ValueError, RecursionError, HTTPException):
        print('Invalid or incomplete completion JSON', file=sys.stderr)
        return 1
    except Exception as exc:
        print(f'One-shot inference failed ({type(exc).__name__}); check GPU lifecycle state',
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    if sys.argv[1:] in (['--help'], ['-h']):
        print('Usage: python3 -B __init__.py one-shot < request.json\n'
              'Nexus operator SSH only. Stdin: {prompt, max_tokens (1–1024), schema}.\n'
              'Thinking disabled. Stdout: one complete chat-completion JSON object with usage.')
        sys.exit(0)
    if sys.argv[1:] != ['one-shot']:
        print('Expected one-shot (see --help)', file=sys.stderr)
        sys.exit(2)
    sys.exit(_one_shot())
