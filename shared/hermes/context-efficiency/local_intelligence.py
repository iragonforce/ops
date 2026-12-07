"""Gather approved evidence for the coordinator's read-only local intelligence tool."""

from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import socket
import stat
import struct
import subprocess
import time
from uuid import UUID


OPERATIONS = ('knowledge', 'analyze', 'draft', 'verify')
TERMINAL = {'completed', 'cancelled', 'failed', 'retry'}
SOCKET = '/opt/data/runtime/tensor-handoff/worker.sock'
OPS = Path('/opt/data/workspace/ops')
ARTIFACTS = Path('/opt/data/runtime/local-intelligence/evidence')
OPS_ORIGINS = {'https://github.com/iragonforce/ops', 'git@github.com:iragonforce/ops'}
MAX_WIRE = 128 * 1024
MAX_FILE = 64 * 1024
MAX_SELECTION = 4600
PENDING_SECONDS = 10
INFERENCE_SECONDS = 65
COMMIT = re.compile(r'[a-f0-9]{40}\Z')
DIGEST = re.compile(r'[a-f0-9]{64}\Z')
FACET = re.compile(r'[a-z0-9][a-z0-9._-]{0,63}\Z')
PATH_PART = re.compile(r'[a-zA-Z0-9_][a-zA-Z0-9_.+-]*\Z')
PROTECTED_PATH = re.compile(
    r'(^|[._-])(auth|private|credentials?|secrets?|passwords?|tokens?|shadow|htpasswd|kubeconfig)'
    r'([._-]|$)|\.(pem|key|p12|pfx|sqlite3?|db)$', re.I)
SENSITIVE = re.compile(
    r'-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|'
    r'Authorization\s*[:=]\s*["\x27]?(?:Bearer|Basic)\s+\S+|'
    r'["\x27]?\b(?:[\w-]*[_-])?(?:token|secret|password|passphrase|api[_-]?key|client[_-]?secret)'
    r'["\x27]?\s*[:=]\s*["\x27]?[A-Za-z0-9/+_.=-]{8,}|'
    r'\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{16,}|'
    r'AKIA[A-Z0-9]{16})\b|(?:https?|ssh)://[^/\s:@]+:[^/\s@]+@', re.I)
SOURCE_NAME = 'local_intelligence'


def safe_text(value):
    if not isinstance(value, str) or any(
            (ord(c) < 32 and c not in '\n\r\t') or c == '\x7f' for c in value):
        raise ValueError('Non-text or control characters in evidence')
    if SENSITIVE.search(value):
        raise ValueError('Sensitive material blocked')
    return value


def safe_path(value):
    if not isinstance(value, str) or not 0 < len(value) <= 240:
        raise ValueError('Invalid evidence path')
    if any(not PATH_PART.fullmatch(part) or PROTECTED_PATH.search(part) for part in value.split('/')):
        raise ValueError('Path outside the public evidence policy')
    return value


def git(*args):
    # Ignore terminal-backend repository redirection, replace refs, and interactive Git prompts.
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    result = subprocess.run(
        ['git', '--no-replace-objects', '--no-optional-locks', '-C', str(OPS), *args],
        check=True, capture_output=True, timeout=2.5, env={**env, 'GIT_TERMINAL_PROMPT': '0'})
    return result.stdout


def ops_revision(requested):
    if (Path(os.fsdecode(git('rev-parse', '--show-toplevel').strip())).resolve() != OPS.resolve()
            or git('remote', 'get-url', 'origin').decode().strip().removesuffix('.git') not in OPS_ORIGINS):
        raise ValueError('Approved public Ops checkout unavailable')
    head = git('rev-parse', '--verify', 'refs/remotes/origin/consolidate^{commit}').decode().strip()
    if not COMMIT.fullmatch(head):
        raise ValueError('Approved public Ops revision unavailable')
    if requested is None or requested == head:
        return head, 'git_public_tip'
    if not isinstance(requested, str) or not COMMIT.fullmatch(requested):
        raise ValueError('Expected a full Git commit')
    git('merge-base', '--is-ancestor', requested, head)
    return requested, 'git_public_historical'


def clipped(text, selector):
    rows = safe_text(text).splitlines()
    term = selector.get('contains')
    start, end = selector.get('start', 1), selector.get('end')
    if (type(start) is not int or start < 1 or (end is not None and
            (type(end) is not int or not start <= end < start + 36))):
        raise ValueError('Invalid evidence line range')
    if term is not None:
        if (not isinstance(term, str) or not 1 <= len(term.encode()) <= 120 or '\n' in term
                or 'start' in selector or 'end' in selector):
            raise ValueError('Literal selector or line range expected')
        hits = [i for i, line in enumerate(rows, 1) if term.casefold() in line.casefold()]
        if not hits:
            raise ValueError('No literal evidence match')
        indices = sorted({j for i in hits[:4] for j in range(max(1, i-3), min(len(rows), i+3)+1)})
        omitted = len(hits) > 4 or len(indices) != len(rows)
    else:
        stop = min(end or start + 29, len(rows))
        indices = list(range(start, stop + 1))
        omitted = start > 1 or stop < len(rows) or end is not None and end > len(rows)
    if not indices:
        raise ValueError('No evidence in selected lines')
    output, size = [], 0
    for i in indices:
        line = f'{i}: {rows[i-1]}'
        size += len(line.encode()) + 1
        if size > MAX_SELECTION:
            omitted = True
            break
        output.append((i, line))
    if not output:
        raise ValueError('Selected line exceeds evidence budget')
    ranges = []
    for i, _ in output:
        if ranges and i == ranges[-1][-1] + 1:
            ranges[-1][-1] = i
        else:
            ranges.append([i, i])
    spans = ','.join(f'{a}-{b}' if a != b else str(a) for a, b in ranges)
    return '\n'.join(line for _, line in output), spans, omitted


def read_git(selector, revision, authority):
    if set(selector) - {'path', 'contains', 'start', 'end', 'role'}:
        raise ValueError('Invalid Git selector')
    path = safe_path(selector['path'])
    # A strict tree mode plus size/type checks excludes symlinks and submodules.
    record = git('ls-tree', '-z', revision, '--', path)
    if not re.fullmatch(rb'100(?:644|755) blob [a-f0-9]{40}\t' + re.escape(os.fsencode(path)) + rb'\0', record):
        raise ValueError('Expected a public regular Git blob')
    object_name = f'{revision}:{path}'
    if int(git('cat-file', '-s', object_name)) > MAX_FILE:
        raise ValueError('Public Git blob exceeds evidence limit')
    text, span, omitted = clipped(git('cat-file', 'blob', object_name).decode(), selector)
    return {'reference': f'{authority} ops@{object_name}:{span}', 'text': text, 'omitted': omitted}


def read_artifact(selector):
    if set(selector) - {'artifact', 'sha256', 'contains', 'start', 'end', 'role'}:
        raise ValueError('Invalid artifact selector')
    name, digest = safe_path(selector['artifact']), selector.get('sha256')
    if '/' in name or not isinstance(digest, str) or not DIGEST.fullmatch(digest):
        raise ValueError('Expected an approved evidence filename and SHA-256')
    fd = os.open(ARTIFACTS, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        root_info = os.fstat(fd)
        if root_info.st_uid != os.geteuid() or root_info.st_mode & 0o077:
            raise ValueError('Evidence directory must be private to the coordinator')
        with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), 'rb') as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or info.st_nlink != 1 or info.st_mode & 0o077 or info.st_size > MAX_FILE):
                raise ValueError('Evidence file must be private, regular and bounded')
            data = stream.read(MAX_FILE + 1)
    finally:
        os.close(fd)
    if len(data) > MAX_FILE or sha256(data).hexdigest() != digest:
        raise ValueError('Evidence digest mismatch')
    text, span, omitted = clipped(data.decode(), selector)
    return {'reference': f'approved_artifact {name}:{span} sha256={digest}',
            'text': text, 'omitted': omitted}


def retrieve(mcp, question, scope):
    try:
        envelope = mcp('qdrant_memory', 'knowledge_search',
                       {'query': question, 'limit': 3, 'current': True, 'origins': ['ops'], 'scope': scope},
                       timeout=30)
        data = envelope.get('structuredContent', {})
        if not envelope.get('ok') or envelope.get('truncated') or data.get('status') != 'ok':
            status = data.get('status')
            label = status if status in ('no_matches', 'queue_timeout', 'retrieval_timeout',
                                         'embedding_failure', 'git_unavailable') else 'unavailable'
            return [], [f'Scoped Qdrant: {label}']
        records = data['records']
        if not isinstance(records, list) or not 1 <= len(records) <= 3:
            raise ValueError('Invalid retrieval record count')
    except (AttributeError, OSError, RuntimeError, ValueError, TypeError, KeyError):
        return [], ['Scoped Qdrant unavailable']
    evidence, gaps = [], []
    for record in records:
        try:
            point, path, rev = str(UUID(record['id'])), safe_path(record['path']), record['revision']
            authority, start, end = record['authority'], record['start'], record['end']
            if (not COMMIT.fullmatch(rev) or authority not in ('git_document', 'historical_git')
                    or type(start) is not int or type(end) is not int or not 1 <= start <= end):
                raise ValueError('Invalid Qdrant provenance')
            text = safe_text(record['text'])
            if not 0 < len(text.encode()) <= 3600:
                raise ValueError('Invalid Qdrant passage size')
            evidence.append({'reference': f'{authority} ops@{rev}:{path}:{start}-{end} point={point}',
                             'text': text, 'omitted': record.get('truncated') is True})
        except (AttributeError, KeyError, TypeError, ValueError):
            gaps.append('Qdrant record withheld by source policy')
    return evidence, gaps


def exchange(payload, deadline):
    frame = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode() + b'\n'
    if len(frame) > MAX_WIRE:
        raise ValueError('Oversized handoff')
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(max(0.01, min(27, deadline - time.monotonic())))
        connection.connect(SOCKET)
        _, uid, _ = struct.unpack('3i', connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid != 28081:
            raise PermissionError('Unexpected Tensor worker identity')
        connection.sendall(frame)
        data = bytearray()
        while len(data) <= MAX_WIRE:
            connection.settimeout(max(0.01, deadline - time.monotonic()))
            chunk = connection.recv(min(16384, MAX_WIRE + 1 - len(data)))
            if not chunk:
                break
            data.extend(chunk)
            if data.endswith(b'\n'):
                break
    if len(data) > MAX_WIRE or not data.endswith(b'\n'):
        raise ValueError('Invalid Tensor response frame')
    return json.loads(data)


def submit(payload, *, job_id=None):
    started = time.monotonic()
    deadline = started + (5 if job_id else INFERENCE_SECONDS)
    pending_until = started + PENDING_SECONDS
    recovering = job_id is not None
    if recovering:
        payload = {'op': 'result', 'job_id': job_id}
    state = 'unavailable'
    while time.monotonic() < deadline:
        try:
            response = exchange(payload, min(deadline, time.monotonic() + 27))
            returned = response['job_id']
            state = response['state']
            if str(UUID(returned)) != returned or (job_id and returned != job_id):
                raise ValueError('Invalid job receipt')
            job_id = returned
            if state == 'completed' and payload['op'] == 'result':
                result = response['result']
                if not isinstance(result, dict) or result.get('trusted') is True:
                    raise ValueError('Invalid local intelligence result')
                return {'state': state, 'job_id': job_id, 'result': result,
                        'inference_wait_seconds': round(time.monotonic() - started, 3)}
            if state in TERMINAL - {'completed'} or (state in {'pending', 'running'} and recovering):
                break
            if state == 'pending' and time.monotonic() >= pending_until:
                break
            if state not in {'pending', 'running', 'completed'}:
                raise ValueError('Unexpected job state')
        except (OSError, AttributeError, ValueError, KeyError, TypeError, RecursionError):
            state = 'unavailable'
            break
        payload = {'op': 'result', 'job_id': job_id}
        if state != 'completed':
            time.sleep(max(0, min(1.5, pending_until - time.monotonic() if state == 'pending'
                                  else deadline - time.monotonic())))
    return {'state': state, 'job_id': job_id, 'inference_wait_seconds': round(time.monotonic() - started, 3),
            'fallback': 'Continue with targeted direct evidence; recover this receipt if useful.' if job_id
                        else 'Continue with targeted direct evidence.'}


def run(args, mcp):
    started = time.monotonic()
    operation = args.get('operation')
    if operation not in OPERATIONS:
        raise ValueError('Unknown local intelligence operation')
    if 'job_id' in args:
        if set(args) != {'operation', 'job_id'} or str(UUID(args['job_id'])) != args['job_id']:
            raise ValueError('Recover with operation and original job_id only')
        return {**submit(None, job_id=args['job_id']), 'trusted': False}

    allowed = {'operation', 'question', 'project', 'host', 'component', 'revision', 'sources', 'snapshot'}
    if set(args) - allowed:
        raise ValueError('Unexpected tool argument')
    question = safe_text(args.get('question'))
    if not question.strip() or len(question.encode()) > 720:
        raise ValueError('Expected a bounded question')
    scope = {key: args[key] for key in ('project', 'host', 'component') if key in args}
    if 'project' not in scope or any(not isinstance(v, str) or not FACET.fullmatch(v) for v in scope.values()):
        raise ValueError('Expected a project and optional literal host/component identifiers')
    selectors = args.get('sources', [])
    if not isinstance(selectors, list) or len(selectors) > 6:
        raise ValueError('Expected up to six bounded evidence selectors')

    snapshot = args.get('snapshot')
    if snapshot is not None:
        if not isinstance(snapshot, dict) or set(snapshot) != {'snapshot', 'revision', 'selectors'}:
            raise ValueError('Expected an approved snapshot ID, full revision and selectors')
        snapshot = {**snapshot, 'objective': question[:180], 'deliverable': 'Bounded evidence',
                    'acceptance': 'Exact approved references'}
    evidence, gaps, revision = [], [], None
    for number, selector in enumerate(selectors, 1):
        if time.monotonic() - started >= 10:
            gaps.append('Remaining explicit evidence omitted by preparation deadline')
            break
        try:
            if (not isinstance(selector, dict) or ('path' in selector) == ('artifact' in selector)
                    or selector.get('role', 'reference') not in ('before', 'after', 'reference')):
                raise ValueError('Invalid evidence selector')
            if 'path' in selector:
                if scope['project'] != 'ops':
                    raise ValueError('Other projects require an approved snapshot')
                if revision is None:
                    revision = ops_revision(args.get('revision'))
                block = read_git(selector, *revision)
            else:
                block = read_artifact(selector)
            block['reference'] = selector.get('role', 'reference') + ' ' + block['reference']
            if block.pop('omitted'):
                gaps.append(f'Selector {number}: excerpt only')
            if sum(len(item['text'].encode()) for item in evidence) + len(block['text'].encode()) > 4600:
                gaps.append(f'Selector {number}: total evidence budget reached')
            else:
                evidence.append(block)
        except (OSError, ValueError, TypeError, subprocess.SubprocessError):
            gaps.append(f'Selector {number}: unavailable, out of policy, or no matching evidence')
    if operation == 'verify' and not {'before', 'after'} <= {block['reference'].split()[0] for block in evidence}:
        gaps.append('No complete before/after evidence pair')
    if operation == 'verify' and not evidence and snapshot is None:
        # Background documentation cannot replace the missing comparison inputs.
        matches, retrieval_gaps = [], []
    else:
        matches, retrieval_gaps = retrieve(mcp, question, {**scope, 'history': operation == 'knowledge'})
    for block in matches:
        if block.pop('omitted'):
            gaps.append('Qdrant passage shortened')
        if sum(len(item['text'].encode()) for item in evidence) + len(block['text'].encode()) <= 5200:
            evidence.append(block)
        else:
            gaps.append('Qdrant passage omitted by total evidence budget')
    gaps.extend(retrieval_gaps)
    timings = {'preparation_seconds': round(time.monotonic() - started, 3), 'qdrant_passages': len(matches)}
    if not evidence and snapshot is None:
        return {'state': 'no_evidence', 'coverage_gaps': gaps, **timings, 'trusted': False}
    response = submit({'op': 'intelligence', 'mode': operation, 'question': question,
                       'evidence': evidence, 'gaps': list(dict.fromkeys(gaps)), 'snapshot': snapshot})
    return {**response, 'coverage_gaps': gaps, **timings, 'trusted': False}


def register(ctx):
    selector = {
        'type': 'object', 'additionalProperties': False,
        'properties': {
            'path': {'type': 'string', 'description': 'Exact public Ops Git path'},
            'artifact': {'type': 'string', 'description': 'Approved private evidence filename, e.g. tests.log'},
            'sha256': {'type': 'string', 'description': 'Required for approved evidence artifacts'},
            'contains': {'type': 'string', 'description': 'Literal anchor for compact excerpts'},
            'start': {'type': 'integer'}, 'end': {'type': 'integer'},
            'role': {'type': 'string', 'enum': ['before', 'after', 'reference']},
        },
    }
    description = (
        'Bounded reasoning over approved Git, Qdrant, and test/log evidence. Use early on eligible '
        'multi-source work so you can inspect targeted citations without loading full source into context. '
        'knowledge recalls decisions, failures and current Git documentation; analyze finds patterns '
        'and explanations; draft returns a small inspectable text artifact; verify compares before/after '
        'evidence and flags regressions and gaps. Select by path and literal anchor or range. '
        'Findings are untrusted and need independent verification. For pending jobs, continue independent '
        'work and recover once by job_id before duplicating the evidence review. '
        'Use direct deterministic tools for simple lookups or unavailable inference.')
    schema = {'name': SOURCE_NAME, 'description': description, 'parameters': {
        'type': 'object', 'required': ['operation'], 'additionalProperties': False,
        'properties': {
            'operation': {'type': 'string', 'enum': list(OPERATIONS)},
            'question': {'type': 'string', 'maxLength': 720, 'description': 'Bounded question and acceptance criteria'},
            'project': {'type': 'string', 'description': 'Required task scope, e.g. ops'},
            'host': {'type': 'string', 'description': 'Optional exact host facet'},
            'component': {'type': 'string', 'description': 'Optional exact component facet'},
            'revision': {'type': 'string', 'description': 'Optional full published Ops SHA; defaults to fetched public tip'},
            'sources': {'type': 'array', 'items': selector, 'maxItems': 6},
            'snapshot': {'type': 'object', 'description': 'Operator-approved worker snapshot for other projects',
                         'required': ['snapshot', 'revision', 'selectors'], 'additionalProperties': False,
                         'properties': {'snapshot': {'type': 'string'}, 'revision': {'type': 'string'},
                                        'selectors': {'type': 'array', 'items': {'type': 'object'}, 'maxItems': 6}}},
            'job_id': {'type': 'string', 'description': 'Recover prior receipt; supply only operation and job_id'},
        },
    }}

    def handle(args, **_):
        from agent.delegation_context import is_delegated_child_context
        if is_delegated_child_context():
            return json.dumps({'state': 'unavailable', 'reason': 'Coordinator-only tool'})
        try:
            return json.dumps(run(args, ctx.call_mcp), ensure_ascii=False)
        except (AttributeError, TypeError, ValueError, RecursionError):
            return json.dumps({'state': 'invalid_request', 'reason': 'Check bounded scope and selector schema'})

    ctx.register_tool(SOURCE_NAME, 'context-efficiency', schema, handle, description=description)
    ctx.register_system_prompt_section(
        'local-intelligence',
        'During planning, execution, or recurring work, consider local_intelligence before reading substantial '
        'approved multi-source evidence for low-risk knowledge, analysis, small drafts or before/after checks. '
        'Send the question and exact paths/ranges or approved artifact references, with no pasted evidence. '
        'Use its findings to advance the task and verify material citations independently. Use direct tools for '
        'simple lookups. Continue directly for unavailable results, and recover a pending receipt once if useful. '
        'Own architecture, writes, risk decisions and final acceptance.',
        max_chars=700)
