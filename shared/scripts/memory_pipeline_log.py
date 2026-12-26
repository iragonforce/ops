"""Private Nexus memory audit sink and read-only report helpers (stdlib only)."""
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import os
from pathlib import Path
import re
import sqlite3
import stat
import time

STATE = Path(os.environ.get('QDRANT_MEMORY_STATE', '/opt/data/state/qdrant-memory'))
BROKER_DB = Path('/var/lib/hermes-tensor-worker/state/gpu-outbox/queue.sqlite3')
MAX_BYTES = 2 * 1024 * 1024
LEVELS = {'INFO', 'WARNING', 'ERROR'}
OPS = {'Lookup', 'Answer', 'Fallback', 'Publication', 'Embedding', 'Admission', 'Index'}
HEX = re.compile(r'[0-9a-f]{32}')
UUID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}')
SAFE = {
    'lookup_id': HEX, 'task_id': HEX, 'point_id': UUID, 'job_id': UUID,
    'source': re.compile(r'(?:docs/(?:current|changes)|shared/scripts|hosts)/[A-Za-z0-9_./@-]{1,220}'),
    'revision': re.compile(r'[0-9a-f]{40}'), 'repository': re.compile(r'[a-z0-9-]+/[a-z0-9_.-]+'),
    'elapsed_ms': re.compile(r'[0-9]{1,9}'), 'count': re.compile(r'[0-9]{1,5}'),
    'route': re.compile(r'tensor|nexus_cpu|unknown'), 'job_state': re.compile(r'pending|running|retry|completed|failed|cancelled'),
    'stage': re.compile(r'index|verify'), 'blob': re.compile(r'[0-9a-f]{40}'),
}


def directory(state):
    return Path(state) / 'pipeline-audit'


def checked(path):
    s = path.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid != os.geteuid() or s.st_mode & 0o077:
        raise PermissionError('memory audit directory must be private')
    return path


def initialize(state=STATE):
    path = directory(state)
    path.mkdir(mode=0o700, exist_ok=True)
    return checked(path)


@contextmanager
def opened(path, flags):
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        s = os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or s.st_uid != os.geteuid() or s.st_mode & 0o077 or s.st_nlink != 1:
            raise PermissionError('memory audit file must be private')
        yield fd
    finally:
        os.close(fd)


def emit(level, operation, code, *, state=STATE, **fields):
    """Best effort; never print or persist raw tool args, outputs, or exception text."""
    if level not in LEVELS or operation not in OPS or not re.fullmatch(r'[A-Z_]{2,40}', code):
        return
    clean = {}
    for k, v in fields.items():
        if k == 'points' and isinstance(v, (tuple, list)):
            ids = [x for x in v[:12] if isinstance(x, str) and UUID.fullmatch(x)]
            if ids:
                clean[k] = ','.join(ids)
        elif k in SAFE and type(v) in (str, int) and SAFE[k].fullmatch(str(v)) and '..' not in str(v).split('/'):
            clean[k] = str(v)
    now = datetime.now(timezone.utc)
    fields_text = ''.join(f' {k}={v}' for k, v in sorted(clean.items()))
    line = f'{now:%m-%d-%H-%M-%S}'
    data = f'[{line}][nexus] [{level}]{operation} : {code}{fields_text} ts={int(now.timestamp())}\n'.encode()
    try:
        path = checked(directory(state))
        with opened(path / '.lock', os.O_RDWR | os.O_CREAT) as lock:
            # Query/audit side effects must never block a memory lookup.
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            current = path / 'pipeline.log'
            with opened(current, os.O_WRONLY | os.O_APPEND | os.O_CREAT) as fd:
                size = os.fstat(fd).st_size
                if not size or size + len(data) <= MAX_BYTES:
                    os.write(fd, data)
                    return
            current.replace(path / 'pipeline.log.1')
            with opened(current, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_EXCL) as fd:
                os.write(fd, data)
    except OSError:
        return


def parse_since(value):
    try:
        when = datetime.fromisoformat(value)
        if when.utcoffset() is not None:
            return int(when.timestamp())
    except (OverflowError, ValueError):
        pass
    raise ValueError('expected an ISO timestamp with timezone, e.g. 2026-12-19T16:00:00Z')


def entries(state=STATE, hours=24, since=None):
    cutoff = max(int(time.time() - hours * 3600), since or 0)
    rows = []
    try:
        path = checked(directory(state))
    except OSError:
        return rows
    for name in ('pipeline.log.1', 'pipeline.log'):
        try:
            with opened(path / name, os.O_RDONLY) as fd, os.fdopen(os.dup(fd), 'r', encoding='ascii') as stream:
                for line in stream.read(MAX_BYTES + 4096).splitlines():
                    ts = line.rsplit(' ts=', 1)[-1]
                    if ts.isdecimal() and int(ts) >= cutoff:
                        rows.append(line)
        except (OSError, UnicodeError):
            continue
    return rows


def parse(line):
    words = line.split(' : ', 1)[-1].split()
    return (words[0], dict(w.split('=', 1) for w in words[1:] if '=' in w)) if words else ('', {})


def tensor_receipt(job_id, path=BROKER_DB):
    """Look up only the IDs and state, never read job inputs or results."""
    if not UUID.fullmatch(job_id):
        raise ValueError('expected a canonical Nexus broker job ID')
    with sqlite3.connect(f'{path.as_uri()}?mode=ro', uri=True, timeout=2) as con:
        row = con.execute('SELECT remote_id, state FROM jobs WHERE id = ? AND kind = ?',
                          (job_id, 'embedding_batch')).fetchone()
    if row is None:
        return None
    remote_id, state = row
    if (remote_id is not None and not UUID.fullmatch(remote_id)) or not SAFE['job_state'].fullmatch(state):
        raise ValueError('invalid broker receipt metadata')
    return {'job_id': job_id, 'tensor_job_id': remote_id, 'state': state}


def trace(lines, identity):
    """Follow direct lookup/request/job/point links plus sources at their exact revision."""
    parsed = [(line, parse(line)[1]) for line in lines]
    keys = {'lookup_id', 'task_id', 'job_id', 'point_id'}
    def source(f):
        return {(f.get('repository', 'iragonforce/ops'), f['source'], f[k])
                for k in ('blob', 'revision') if f.get('source') and f.get(k)}
    if not (HEX.fullmatch(identity) or UUID.fullmatch(identity)):
        raise ValueError('trace ID must be a lookup, task, job or point ID')
    # Direction matters: a later lookup that cites this point must not pull in
    # every other candidate that that lookup happened to return.
    ids = {identity}
    publications = set()
    for _ in range(4):
        for line, f in parsed:
            linked = {f[k] for k in ('lookup_id', 'task_id', 'job_id') if k in f}
            if ']Index : ' in line and f.get('point_id'):
                linked.add(f['point_id'])
            s = source(f)
            if ids & linked or s & publications:
                ids.update(linked)
                if f.get('point_id'):
                    ids.add(f['point_id'])
                publications.update(s)
    return [line for line, f in parsed if ids & {f[k] for k in keys if k in f}
            or ids.intersection(f.get('points', '').split(','))]


def summary(lines):
    lines = list(lines)
    counts = Counter()
    outcomes, index, candidate_reuse, jobs, publications, index_delay = {}, {}, {}, {}, {}, {}
    attempted, fallback, cited, indexed, written = set(), set(), set(), set(), set()
    for line in lines:
        code, f = parse(line)
        counts[code] += 1
        lookup, point, job, ts = f.get('lookup_id'), f.get('point_id'), f.get('job_id'), int(f['ts'])
        if ']Lookup : ' in line and lookup:
            attempted.add(lookup)
            outcomes[lookup] = code
        if code == 'DISCOVERY_TOOL_OBSERVED' and lookup:
            fallback.add(lookup)
        task = f.get('task_id')
        if code == 'PUBLISHED_SOURCE_QUEUED' and task:
            publications.setdefault(task, ts)
        if code == 'POINT_STORED' and point:
            written.add(point)
        if code == 'POINT_VERIFIED' and point:
            indexed.add(point)
            index.setdefault(point, ts)
            if task in publications:
                index_delay.setdefault(task, max(0, ts - publications[task]))
        if code == 'CITED_WITHOUT_FALLBACK' and lookup:
            cited.add(lookup)
            if point:
                candidate_reuse[lookup] = (point, ts)
        if job and code in {'QUEUED', 'WAITING', 'EMBEDDING_RUNNING', 'EMBEDDING_READY', 'EMBEDDING_FAILED'}:
            jobs[job] = code
    routes, answered = {}, {}
    for line in lines:
        code, fields = parse(line)
        uid = fields.get('lookup_id')
        if uid and code in {'CANDIDATES', 'NO_MATCHES'}:
            routes[uid] = fields.get('route', 'unknown')
        if uid and code in {'CITED_WITHOUT_FALLBACK', 'ANSWER_AFTER_DISCOVERY', 'ANSWER_UNCLASSIFIED'}:
            answered[uid] = code
    by_route = dict(Counter(routes.values()))
    completed_outcomes = dict(Counter(answered.values()))
    unanswered = len(attempted.difference(answered))
    return dict(by_route=by_route, completed_outcomes=completed_outcomes, unanswered=unanswered,
                lookups=len(attempted), returned_candidates=sum(v == 'CANDIDATES' for v in outcomes.values()),
                no_matches=sum(v == 'NO_MATCHES' for v in outcomes.values()),
                lookup_errors=sum(v not in {'STARTED', 'CANDIDATES', 'NO_MATCHES', 'METADATA_UNAVAILABLE'}
                                  for v in outcomes.values()),
                lookup_no_result_event=sum(v == 'STARTED' for v in outcomes.values()),
                lookup_metadata_unavailable=sum(v == 'METADATA_UNAVAILABLE' for v in outcomes.values()),
                cited_without_fallback=len(cited), discovery_observed=len(fallback),
                unresolved_lookup_outcomes=len(attempted - cited - fallback),
                verified_points=len(indexed),
                points_written=len(written),
                verified_point_reuses=sum(p in index and index[p] <= t for p, t in candidate_reuse.values()),
                embedding_jobs_waiting=sum(v in {'QUEUED', 'WAITING'} for v in jobs.values()),
                embedding_jobs_running=sum(v == 'EMBEDDING_RUNNING' for v in jobs.values()),
                embedding_jobs_failed=sum(v == 'EMBEDDING_FAILED' for v in jobs.values()),
                time_to_first_verified_point_seconds=dict(samples=len(index_delay),
                    max=max(index_delay.values(), default=None)),
                events=dict(sorted(counts.items())))
