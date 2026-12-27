"""Persist Nexus GPU requests and receipts for the existing Tensor handoff."""

from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import time
import uuid


WAITING = {'pending', 'running', 'retry'}
TERMINAL = {'completed', 'failed', 'cancelled'}
RETRY_SECONDS = 8
POLL_SECONDS = 3


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                      allow_nan=False)


def valid_id(value):
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value
    except ValueError:
        return False


class Outbox:
    """Nexus receipts use local job IDs; only Tensor decides execution order."""

    def __init__(self, path):
        self.path = Path(path)
        parent = self.path.parent
        parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if parent.is_symlink() or parent.stat().st_uid != os.geteuid() or parent.stat().st_mode & 0o077:
            raise ValueError('GPU outbox directory must be private')
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise ValueError('GPU outbox database must be private')
        finally:
            os.close(fd)
        with self.db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL, digest TEXT NOT NULL,
                    request TEXT NOT NULL, attachment BLOB NOT NULL, source TEXT,
                    remote_id TEXT, state TEXT NOT NULL DEFAULT 'pending',
                    result TEXT, next_at REAL NOT NULL DEFAULT 0
                )
            """)

        for directory in (parent, parent.parent):
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=4)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA synchronous=FULL')
            yield db

    def submit(self, job_id, kind, header, *, body=b'', source=None):
        if not valid_id(job_id):
            raise ValueError('Expected a canonical Nexus job UUID')
        # Preserve the legacy Qwen wire field order because Tensor's existing
        # digest includes its normalized request bytes. Fingerprints remain
        # independent of JSON field order for Nexus-side replay.
        request = json.dumps(header, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
        source_json = encode(source) if source is not None else None
        digest = hashlib.sha256(encode([kind, header, source]).encode() + b'\0')
        digest.update(body)
        fingerprint = digest.hexdigest()
        with self.db() as db:
            db.execute("""
                INSERT INTO jobs (id,kind,digest,request,attachment,source) VALUES (?,?,?,?,?,?)
                ON CONFLICT(id) DO NOTHING
            """, (job_id, kind, fingerprint, request, body, source_json))
            row = db.execute('SELECT digest,state FROM jobs WHERE id=?', (job_id,)).fetchone()
            if row['digest'] != fingerprint:
                raise ValueError('Request UUID already belongs to a different GPU job')
        return {'job_id': job_id, 'state': row['state']}

    def embedding_owner(self, job_id):
        if not valid_id(job_id):
            raise ValueError('invalid job')
        with self.db() as db:
            row = db.execute('SELECT kind FROM jobs WHERE id=?', (job_id,)).fetchone()
        if row is None:
            return 'absent'
        return 'tensor' if row['kind'] == 'embedding_batch' else 'conflict'

    def status(self, job_id):
        with self.db() as db:
            row = db.execute('SELECT state,result FROM jobs WHERE id=?', (job_id,)).fetchone()
        if row is None:
            return None
        value = {'job_id': job_id, 'state': row['state']}
        if row['state'] == 'completed':
            value['result'] = json.loads(row['result'])
        return value

    def step(self, send, chat_result, *, now=None):
        """Reconcile one durable operation. Unknown outcomes keep the original request."""
        now = time.time() if now is None else now
        with self.db() as db:
            head = db.execute("""
                SELECT id,next_at FROM jobs WHERE remote_id IS NULL AND state='pending'
                ORDER BY rowid LIMIT 1
            """).fetchone()
            if head is not None and head['next_at'] <= now:
                row = db.execute('SELECT * FROM jobs WHERE id=?', (head['id'],)).fetchone()
            else:
                row = db.execute("""
                    SELECT id,kind,source,remote_id,state FROM jobs
                    WHERE remote_id IS NOT NULL AND state IN ('pending','running','retry') AND next_at<=?
                    ORDER BY next_at,rowid LIMIT 1
                """, (now,)).fetchone()
        if row is None:
            return False
        job = row['id']
        remote = row['remote_id']
        try:
            if remote is None:
                reply = send(json.loads(row['request']), row['attachment'])
                remote = reply['job_id']
                if not valid_id(remote) or reply['state'] not in WAITING | TERMINAL:
                    raise ValueError('Invalid Tensor receipt')
                # Even a completed submit replay needs a separate result lookup.
                with self.db() as db:
                    db.execute('UPDATE jobs SET remote_id=?,next_at=? WHERE id=?', (remote, now, job))
                return True
            if row['kind'] == 'qwen_chat':
                reply = send({'job_id': remote, 'durable': True}, b'')
                if 'choices' in reply:
                    source = json.loads(row['source']) if row['source'] is not None else None
                    try:
                        result = chat_result(job, reply, source)
                    except (ValueError, TypeError, KeyError):
                        result = None
                    reply = {'job_id': remote, 'state': 'completed' if result is not None else 'failed',
                             'result': result}
            else:
                reply = send({'gpu_result': row['kind'], 'job_id': remote}, b'')
            state = reply['state']
            if reply['job_id'] != remote or state not in WAITING | TERMINAL:
                raise ValueError('Invalid Tensor result')
            result = encode(reply['result']) if state == 'completed' else None
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            with self.db() as db:
                db.execute('UPDATE jobs SET next_at=? WHERE id=?', (now + RETRY_SECONDS, job))
            return False
        with self.db() as db:
            if state in TERMINAL:
                db.execute("UPDATE jobs SET state=?,result=?,attachment=X'' WHERE id=?", (state, result, job))
            else:
                db.execute('UPDATE jobs SET state=?,next_at=? WHERE id=?', (state, now + POLL_SECONDS, job))
        return True
