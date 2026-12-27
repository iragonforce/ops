"""Profile-local embedding status. Never accept model input, output or a destination path from jobs."""
from contextlib import closing
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import uuid

PROFILES = {'tensor': 'cortex', 'qubit': 'neuron', 'nexus': 'default'}
STATES = {'queued', 'running', 'completed', 'deferred', 'failed', 'cancelled'}
STAGES = {'query', 'index', 'verify', 'backfill'}
FP16 = 'qwen3-embedding:8b-fp16'
Q4 = 'qwen3-embedding:8b-q4_K_M'

def activity(*, host, job_id, stage, state, attempt, count, model):
    agent = PROFILES[host]
    if str(uuid.UUID(job_id)) != job_id or state not in STATES or stage not in STAGES:
        raise ValueError('invalid activity identity')
    if type(attempt) is not int or not 0 <= attempt <= 999 or type(count) is not int or not 1 <= count <= 3:
        raise ValueError('invalid activity counters')
    if model != FP16 and not (host == 'nexus' and stage == 'query' and model == Q4):
        raise ValueError('invalid activity model')
    event_id = uuid.uuid5(uuid.UUID(job_id), f'{host}:{stage}:{attempt}:{state}').hex
    text = (f'Embedding {state} | {host} | {stage} | {model} | batch {count} | '
            f'attempt {attempt} | job {job_id}')
    return agent, event_id, text


def deliver(db, day, event):
    import datetime
    date = datetime.date.fromisoformat(day)
    agent, uid, text = activity(**event)
    label = 'Nexus' if agent == 'default' else agent
    sid = 'embed-' + uuid.uuid5(uuid.NAMESPACE_URL, f'local:{label}:{date}').hex
    title = f'{label} · Embeddings · {date}'
    if db.get_session(sid) is None:
        db.create_session(sid, source='local')
    if (db.get_session(sid) or {}).get('title') != title:
        db.set_session_title(sid, title)
    if db.get_session(sid).get('title') != title:
        raise RuntimeError('activity title readback failed')
    if not any(m.get('message_uid') == uid or m.get('content') == text for m in db.get_messages(sid)):
        db.append_message(sid, 'assistant', content=text, finish_reason='stop', message_uid=uid)
    if sum(m.get('content') == text for m in db.get_messages(sid)) != 1:
        raise RuntimeError('activity readback failed')
    return sid


def profile(host):
    return Path('/opt/data') if host == 'nexus' else Path.home() / '.hermes/profiles' / PROFILES[host]


def settings(home, host):
    path = home / 'embedding-agent.json'
    if path.is_symlink() or home.is_symlink() or home.stat().st_uid != os.getuid():
        raise ValueError('unexpected embedding profile')
    if json.loads(path.read_bytes()) != dict(host=host, profile=PROFILES[host], embedding_model=FP16, dimensions=4096):
        raise ValueError('invalid embedding agent')


def spool(home):
    folder = home / 'embedding-events'
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
        raise ValueError('unsafe event folder')
    return folder


def recover_queries(home, events):
    """Recover only successful Q4 lookups; never turn a submission or timeout into a result."""
    for code, fields in events:
        if code not in ('CANDIDATES', 'NO_MATCHES') or fields.get('route') != 'nexus_cpu':
            continue
        try:
            uid = str(uuid.UUID(hex=fields['lookup_id']))
            day = datetime.fromtimestamp(int(fields['ts']), timezone.utc).date().isoformat()
        except (ValueError, OverflowError, KeyError, TypeError, OSError):
            continue
        stage_event(home, dict(host='nexus', job_id=uid, stage='query', state='completed',
                               attempt=1, count=1, model=Q4), day=day)


def stage_event(home, event, *, day=None):
    _, uid, _ = activity(**event)
    with closing(sqlite3.connect(spool(home) / 'events.db', timeout=1)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS events(uid TEXT PRIMARY KEY, job TEXT, day TEXT, data TEXT, sent INTEGER)')
        db.execute('CREATE INDEX IF NOT EXISTS jobs ON events(job)')
        day = day or datetime.now(timezone.utc).date().isoformat()
        db.execute('INSERT OR IGNORE INTO events VALUES (?, ?, coalesce((SELECT day FROM events WHERE job=? LIMIT 1), ?), ?, 0)',
                   (uid, event['job_id'], event['job_id'], day, json.dumps(event)))


def flush(home, host, store):
    folder = spool(home)
    if not (folder / 'events.db').exists():
        return 0
    with (folder / 'deliver.lock').open('a') as lock, closing(sqlite3.connect(folder / 'events.db')) as db:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rows = db.execute('SELECT uid, day, data FROM events WHERE sent=0 ORDER BY rowid LIMIT 100').fetchall()
        for uid, day, data in rows:
            event = json.loads(data)
            if event['host'] != host or activity(**event)[1] != uid:
                raise ValueError('wrong agent')
            deliver(store, day, event)
            with db:
                db.execute('UPDATE events SET sent=1 WHERE uid=?', (uid,))
        return len(rows)


def flush_local(host):
    from hermes_constants import get_hermes_home
    from hermes_state import SessionDB
    home = profile(host)
    settings(home, host)
    if Path(get_hermes_home()).resolve() != home.resolve() or (home / 'state.db').is_symlink():
        raise ValueError('profile mismatch')
    with closing(SessionDB()) as db:
        return flush(home, host, db)


def notify(host, job_id, stage, state, attempt, count, model):
    home = profile(host)
    if not (home / 'embedding-agent.json').exists():
        return
    settings(home, host)
    stage_event(home, dict(host=host, job_id=job_id, stage=stage, state=state,
                           attempt=attempt, count=count, model=model))
    request_flush(host)


def request_flush(host):
    home = profile(host)
    # No database handles or inherited model credentials cross the interpreter boundary.
    root = Path('/opt/hermes') if host == 'nexus' else Path.home() / '.hermes/hermes-agent'
    arch = 'darwin-arm64' if host == 'qubit' else 'linux-x64'
    python = (root / '.venv/bin/python3' if host == 'nexus' else
              root.parent / 'tools' / ('python-3.14.9+20261021-' + arch) / 'bin/python3')
    env = dict(HOME=str(Path.home()), HERMES_HOME=str(home), PATH='/usr/bin:/bin',
               PYTHONPATH=os.pathsep.join([str(Path(__file__).resolve().parent), str(root)]))
    setup = ('' if host == 'nexus' else
             "from pathlib import Path; from pm.environments import activate_dependencies; "
             "activate_dependencies(Path.home()/'.hermes/hermes-agent'); ")
    try:
        subprocess.run([str(python), '-BsP', '-c', setup + 'import embedding_activity as a; a.flush_local(' + repr(host) + ')'],
                       env=env, cwd=home, timeout=3, check=True, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        print('embedding activity pending local replay', file=sys.stderr)
