#!/usr/bin/env python3
"""Durable Tensor GPU queue shared by the admitted workload adapters.

Usage: tensor-gpu-queue.py --help
Source of truth: iragonforce/ops; public snapshot target: iragonforce/tensor.

The CLI executes synthetic fixtures only. Python callers may record typed jobs,
but must supply their own validated admission and idempotent workload adapters.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import syslog
import time
import uuid

SCHEMA_VERSION = 4
DEFAULT_DIR = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "tensor-gpu-queue"
RETRY_BASE_SECONDS = 60
MAX_UNFINISHED_QWEN = 8
MAX_SOURCE_LEN = 256
INTERACTIVE_EMBED_SOURCE = "interactive_embedding"
INTERACTIVE_EMBED_TTL = 30
TYPED_KINDS = ("embedding_batch", "mineru_pdf", "qwen_chat", "tts_wav")
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
DIGEST = re.compile(r"[0-9a-f]{64}\Z")


class QueueError(Exception):
    """Expected operator/recovery failure with no traceback required."""


def ensure_private_state(db_path: Path) -> None:
    """Reject symlinks, unexpected owners and insecure existing permissions."""
    parent = db_path.parent
    if parent.is_symlink() or db_path.is_symlink():
        raise QueueError("Refusing symlink queue state")
    if not parent.exists():
        parent.mkdir(mode=0o700, parents=True)
    info = parent.stat()
    if not parent.is_dir() or info.st_uid != os.geteuid() or (info.st_mode & 0o077):
        raise QueueError("Queue directory must be owned by the caller and mode 0700")
    if db_path.exists():
        info = db_path.stat()
        if not db_path.is_file() or info.st_uid != os.geteuid() or (info.st_mode & 0o077):
            raise QueueError("Queue database must be caller-owned, regular, mode 0600")


def idempotency_key(kind: str, source: str) -> str:
    # Preserve Stage 1 synthetic identities across migration.
    return hashlib.sha256((kind + "\0" + source).encode("utf-8")).hexdigest()

def typed_idempotency_key(kind: str, revision: str, digest: str) -> str:
    return hashlib.sha256(json.dumps([kind, revision, digest], separators=(",", ":")).encode()).hexdigest()

def _token(value: str | None, label: str) -> None:
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise QueueError(f"{label} must be an opaque 1–128 character token, not a path or content")


def log_job(kind: str, job_id: str, state: str, attempt: int) -> None:
    if kind not in TYPED_KINDS or not re.fullmatch(r'[0-9a-f-]{32,36}', job_id):
        return
    try:
        syslog.openlog('tensor-gpu')
        syslog.syslog(syslog.LOG_INFO,
                      f'event=gpu-job kind={kind} id={job_id} state={state} attempt={attempt}')
    except OSError:
        pass  # Log delivery cannot undo a committed queue operation.


class Queue:
    def __init__(self, path: Path):
        self.path = path
        ensure_private_state(path)
        if not path.exists():
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            except FileExistsError:
                ensure_private_state(path)
            else:
                os.close(fd)
        previous = os.umask(0o077)
        try:
            self.db = sqlite3.connect(str(path), timeout=20, isolation_level=None)
        finally:
            os.umask(previous)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA busy_timeout=20000")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self._initialize()

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> "Queue":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @contextlib.contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def _initialize(self) -> None:
        if self.db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION:
            return
        with self.transaction():
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3, SCHEMA_VERSION):
                raise QueueError(f"Unsupported database schema version: {version}")
            if version in (1, 2, 3):
                self.db.execute("ALTER TABLE jobs RENAME TO jobs_previous")
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT NOT NULL UNIQUE,
                    kind TEXT NOT NULL CHECK(kind IN ('synthetic','embedding_batch','mineru_pdf','qwen_chat','tts_wav')),
                    source TEXT NOT NULL,
                    operation_revision TEXT,
                    input_digest TEXT,
                    payload_ref TEXT,
                    dedup_key TEXT NOT NULL UNIQUE,
                    priority INTEGER NOT NULL,
                    state TEXT NOT NULL CHECK(state IN
                        ('pending','retry','running','completed','failed','cancelled')),
                    attempts INTEGER NOT NULL DEFAULT 0,
                    max_attempts INTEGER NOT NULL DEFAULT 3,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    available_at REAL NOT NULL,
                    lease_owner TEXT,
                    lease_until REAL,
                    lease_token TEXT,
                    last_error TEXT,
                    result_ref TEXT
                )
            """)
            if version == 1:
                self.db.execute("""
                    INSERT INTO jobs (seq,id,kind,source,dedup_key,priority,state,attempts,
                        max_attempts,created_at,updated_at,available_at,lease_owner,lease_until,
                        last_error,result_ref)
                    SELECT seq,id,kind,source,dedup_key,priority,state,attempts,max_attempts,
                        created_at,updated_at,available_at,lease_owner,lease_until,last_error,result_ref
                    FROM jobs_previous
                """)
            if version in (2, 3):
                self.db.execute("INSERT INTO jobs SELECT * FROM jobs_previous")
            if version in (1, 2, 3):
                self.db.execute("DROP TABLE jobs_previous")
            self.db.execute("""
                CREATE INDEX IF NOT EXISTS jobs_ready
                ON jobs(state, available_at, priority DESC, seq)
            """)
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY, value TEXT NOT NULL
                )
            """)
            self.db.execute("INSERT OR IGNORE INTO settings VALUES('paused','0')")
            self.db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    @staticmethod
    def _check_source(source: str) -> None:
        if not source or len(source) > MAX_SOURCE_LEN or any(ord(c) < 32 for c in source):
            raise QueueError("Synthetic source must contain 1–256 printable characters")

    def submit(self, source: str, priority: int = 0, max_attempts: int = 3, now: float | None = None) -> tuple[str, bool]:
        rows = self.submit_batch([source], priority, max_attempts, now)
        return rows[0]

    def submit_batch(self, sources: list[str], priority: int = 0, max_attempts: int = 3,
                     now: float | None = None) -> list[tuple[str, bool]]:
        if not (-20 <= priority <= 20) or not (1 <= max_attempts <= 10):
            raise QueueError("priority must be -20..20 and max-attempts 1..10")
        if not (1 <= len(sources) <= 1000):
            raise QueueError("Submit 1–1000 synthetic jobs per batch")
        for source in sources:
            self._check_source(source)
        now = time.time() if now is None else now
        result: list[tuple[str, bool]] = []
        with self.transaction():
            for source in sources:
                key = idempotency_key("synthetic", source)
                job_id = str(uuid.uuid4())
                row = self.db.execute("""
                    INSERT INTO jobs (
                        id,kind,source,dedup_key,priority,state,attempts,max_attempts,
                        created_at,updated_at,available_at
                    ) VALUES (?, 'synthetic', ?, ?, ?, 'pending',0,?,?,?,?)
                    ON CONFLICT(dedup_key) DO NOTHING
                    RETURNING id
                """, (job_id, source, key, priority, max_attempts, now, now, now)).fetchone()
                if row is None:
                    existing = self.db.execute("SELECT id FROM jobs WHERE dedup_key=?", (key,)).fetchone()
                    if existing is None:
                        raise QueueError("Deduplication lookup unexpectedly failed")
                    result.append((existing["id"], False))
                else:
                    result.append((row["id"], True))
        return result

    def submit_typed(self, kind: str, operation_revision: str, input_digest: str,
                     payload_ref: str, priority: int = 0, max_attempts: int = 3,
                     now: float | None = None, *, interactive: bool = False) -> tuple[str, bool]:
        """Record an opaque protected-state reference; caller verifies input digest.

        Digest covers canonical input batch/document; revision covers operation
        and effective model/config. Duplicate requests retain the original ref.
        """
        if kind not in TYPED_KINDS:
            raise QueueError("Unsupported typed job kind")
        if interactive and kind != "embedding_batch":
            raise QueueError("Interactive expiration is limited to embeddings")
        _token(operation_revision, "operation_revision")
        _token(payload_ref, "payload_ref")
        if not isinstance(input_digest, str) or not DIGEST.fullmatch(input_digest):
            raise QueueError("input_digest must be lowercase SHA-256 hex")
        if not (-20 <= priority <= 20) or not (1 <= max_attempts <= 10):
            raise QueueError("priority must be -20..20 and max-attempts 1..10")
        now = time.time() if now is None else now
        job_id = str(uuid.uuid4())
        key = idempotency_key(INTERACTIVE_EMBED_SOURCE, job_id) if interactive else typed_idempotency_key(
            kind, operation_revision, input_digest)
        source = INTERACTIVE_EMBED_SOURCE if interactive else kind
        if interactive:
            max_attempts = 1
        with self.transaction():
            if kind == "qwen_chat":
                existing = self.db.execute("SELECT id FROM jobs WHERE dedup_key=?", (key,)).fetchone()
                if existing is not None:
                    return existing["id"], False
                count = self.db.execute("""
                    SELECT COUNT(*) FROM jobs WHERE kind='qwen_chat'
                        AND state IN ('pending','retry','running')
                """).fetchone()[0]
                if count >= MAX_UNFINISHED_QWEN:
                    raise QueueError("Qwen queue is full")
            row = self.db.execute("""
                INSERT INTO jobs (id,kind,source,operation_revision,input_digest,payload_ref,
                    dedup_key,priority,state,attempts,max_attempts,created_at,updated_at,available_at)
                VALUES (?,?,?,?,?,?,?,?,'pending',0,?,?,?,?)
                ON CONFLICT(dedup_key) DO NOTHING RETURNING id
            """, (job_id, kind, source, operation_revision, input_digest, payload_ref,
                  key, priority, max_attempts, now, now, now)).fetchone()
            if row is not None:
                return row["id"], True
            existing = self.db.execute("SELECT id FROM jobs WHERE dedup_key=?", (key,)).fetchone()
            if existing is None:
                raise QueueError("Deduplication lookup unexpectedly failed")
            return existing["id"], False

    def paused(self) -> bool:
        return self.db.execute("SELECT value FROM settings WHERE key='paused'").fetchone()[0] == "1"

    def set_paused(self, value: bool) -> None:
        with self.transaction():
            self.db.execute("UPDATE settings SET value=? WHERE key='paused'", ("1" if value else "0",))

    def recover_stale(self, now: float | None = None, *, worker_stopped: bool = False,
                      saved_result=None) -> int:
        """Recover expired claims, or typed claims under verified exclusive worker ownership."""
        now = time.time() if now is None else now
        with self.transaction():
            rows = self.db.execute("""
                SELECT * FROM jobs
                WHERE state='running' AND (lease_until<=? OR (? AND kind!='synthetic'))
            """, (now, worker_stopped)).fetchall()
            for row in rows:
                result_ref = saved_result(row) if saved_result is not None else None
                if result_ref is not None:
                    _token(result_ref, "recovered result_ref")
                    self.db.execute("""
                        UPDATE jobs SET state='completed',updated_at=?,available_at=?,
                            lease_owner=NULL,lease_until=NULL,lease_token=NULL,result_ref=?,last_error=NULL
                        WHERE id=?
                    """, (now, now, result_ref, row['id']))
                    continue
                # A PDF conversion may have crossed the external POST boundary;
                # its outcome is unknown until explicitly reconciled.
                failed = row["kind"] == "mineru_pdf" or row["attempts"] >= row["max_attempts"]
                self.db.execute("""
                    UPDATE jobs SET state=?,updated_at=?,available_at=?,
                        lease_owner=NULL,lease_until=NULL,lease_token=NULL,
                        last_error='Expired worker lease; previous attempt outcome unknown'
                    WHERE id=?
                """, ("failed" if failed else "retry", now,
                      now + RETRY_BASE_SECONDS * 2 ** max(0, row["attempts"] - 1), row["id"]))
            return len(rows)

    def refuse_interactive(self) -> None:
        """USER withdraws pending interactive requests; durable and running jobs stay."""
        self.db.execute("""
            UPDATE jobs SET state='cancelled', updated_at=?, last_error='tensor_user'
            WHERE kind='embedding_batch' AND source=? AND state='pending' AND attempts=0
        """, (time.time(), INTERACTIVE_EMBED_SOURCE))

    def expire_interactive(self, now: float) -> None:
        """Fence expired search jobs before claim. Durable and running jobs are excluded."""
        self.db.execute("""
            UPDATE jobs SET state='cancelled', updated_at=?, last_error='interactive_deadline'
            WHERE kind='embedding_batch' AND source=? AND created_at<=?
                AND state='pending' AND attempts=0
                AND lease_owner IS NULL AND lease_until IS NULL AND lease_token IS NULL
        """, (now, INTERACTIVE_EMBED_SOURCE, now - INTERACTIVE_EMBED_TTL))

    def fifo_head(self, now: float | None = None) -> sqlite3.Row | None:
        """Oldest unfinished typed job, including running or delayed work."""
        self.expire_interactive(time.time() if now is None else now)
        return self.db.execute("""
            SELECT id,kind,source,operation_revision,input_digest,payload_ref,attempts,state,available_at
            FROM jobs WHERE state IN ('pending','retry','running')
                AND kind IN (""" + ",".join("?" for _ in TYPED_KINDS) + """)
            ORDER BY seq LIMIT 1
        """, TYPED_KINDS).fetchone()

    def claim(self, activity: str, worker: str, now: float | None = None,
              lease_seconds: int = 300, kinds: tuple[str, ...] = ("synthetic",),
              *, fifo: bool = False, expected_job_id: str | None = None) -> dict | None:
        """Claim under a transaction. Callers must verify the real idle signal."""
        if activity not in ("active", "idle", "unknown"):
            raise QueueError("Invalid simulated activity")
        if not worker or lease_seconds < 10:
            raise QueueError("Worker identity and lease >=10s required")
        if not kinds or any(k not in ("synthetic", *TYPED_KINDS) for k in kinds):
            raise QueueError("Invalid claim kinds")
        if activity != "idle":
            return None
        now = time.time() if now is None else now
        with self.transaction():
            if self.paused():
                return None
            if fifo:
                row = self.fifo_head(now)
                if (row is None or row["kind"] not in kinds or row["state"] == "running"
                        or row["available_at"] > now):
                    return None
            else:
                self.expire_interactive(now)
                row = self.db.execute("""
                    SELECT id,kind,source,operation_revision,input_digest,payload_ref,attempts FROM jobs
                    WHERE state IN ('pending','retry') AND available_at<=?
                        AND kind IN (""" + ",".join("?" for _ in kinds) + """)
                    ORDER BY priority DESC, seq ASC LIMIT 1
                """, (now, *kinds)).fetchone()
            if row is None or (expected_job_id is not None and row["id"] != expected_job_id):
                return None
            token = uuid.uuid4().hex
            self.db.execute("""
                UPDATE jobs SET state='running', attempts=attempts+1,
                    lease_owner=?,lease_until=?,lease_token=?,updated_at=?
                WHERE id=?
            """, (worker, now+lease_seconds, token, now, row["id"]))
            claimed = dict(row)
            claimed.update(attempt=row["attempts"] + 1, lease_token=token,
                           lease_until=now + lease_seconds)
        log_job(row['kind'], row['id'], 'running', claimed['attempt'])
        return claimed

    def finish(self, job_id: str, worker: str, now: float | None = None,
               error: str | None = None, *, attempt: int | None = None,
               lease_token: str | None = None, result_ref: str | None = None,
               retryable: bool = True) -> str:
        now = time.time() if now is None else now
        with self.transaction():
            row = self.db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            if (row is None or row["state"] != "running" or row["lease_owner"] != worker
                    or row["lease_until"] <= now
                    or (attempt is not None and attempt != row["attempts"])
                    or (lease_token is not None and lease_token != row["lease_token"])
                    or (row["kind"] != "synthetic" and
                        (attempt is None or lease_token is None))):
                raise QueueError("Job is not running under this worker lease")
            if error is None:
                state = "completed"
                due = now
                if row["kind"] == "synthetic":
                    if result_ref is not None:
                        raise QueueError("Synthetic results are fixed")
                    result_ref = "synthetic:completed"
                else:
                    _token(result_ref, "result_ref")
                last_error = None
            else:
                if row["kind"] != "synthetic":
                    _token(error, "error code")
                if result_ref is not None:
                    raise QueueError("Failed jobs cannot carry a result")
                state = ("retry" if retryable and row["kind"] != "mineru_pdf" and
                         row["attempts"] < row["max_attempts"] else "failed")
                due = now + RETRY_BASE_SECONDS * 2 ** max(0, row["attempts"] - 1)
                result_ref = None
                last_error = error[:512]
            self.db.execute("""
                UPDATE jobs SET state=?, available_at=?, updated_at=?,
                    lease_owner=NULL, lease_until=NULL, lease_token=NULL,
                    result_ref=?, last_error=?
                WHERE id=?
            """, (state, due, now, result_ref, last_error, job_id))
        log_job(row['kind'], job_id, state, row['attempts'])
        return state

    def transition(self, job_id: str, operation: str, now: float | None = None) -> str:
        now = time.time() if now is None else now
        with self.transaction():
            row = self.db.execute("SELECT state,kind,source FROM jobs WHERE id=?", (job_id,)).fetchone()
            if row is None:
                raise QueueError("Unknown job")
            state = row["state"]
            if operation == "cancel" and state in ("pending", "retry", "failed"):
                target = "cancelled"
                self.db.execute("UPDATE jobs SET state=?,updated_at=? WHERE id=?", (target, now, job_id))
            elif (operation == "retry" and state == "failed" and row["kind"] != "mineru_pdf"
                  and row["source"] != INTERACTIVE_EMBED_SOURCE):
                target = "pending"
                self.db.execute("""
                    UPDATE jobs SET state=?,attempts=0,available_at=?,updated_at=?,last_error=NULL
                    WHERE id=?
                """, (target, now, now, job_id))
            else:
                raise QueueError(f"Refusing {operation} for {state} job")
            return target

    def reconcile_pdf_result(self, job_id: str, payload_ref: str, result_ref: str,
                             now: float | None = None) -> None:
        """Record externally verified artifacts after an expired/failed PDF attempt.

        The caller must validate the durable manifest and every artifact first;
        this never creates a new native task or takes over a running lease.
        """
        _token(payload_ref, "payload_ref")
        _token(result_ref, "result_ref")
        now = time.time() if now is None else now
        with self.transaction():
            row = self.db.execute("""
                UPDATE jobs SET state='completed', result_ref=?, last_error=NULL,
                    updated_at=?, available_at=?
                WHERE id=? AND kind='mineru_pdf' AND payload_ref=? AND state='failed'
                RETURNING id
            """, (result_ref, now, now, job_id, payload_ref)).fetchone()
            if row is None:
                raise QueueError("PDF result is not a failed job with matching payload")

    def summary(self) -> dict:
        counts = {r["state"]: r["n"] for r in self.db.execute(
            "SELECT state,COUNT(*) AS n FROM jobs GROUP BY state"
        ).fetchall()}
        return {"paused": self.paused(), "counts": counts, "total": sum(counts.values())}

    def list_jobs(self, limit: int = 30, kind: str | None = None) -> list[dict]:
        return job_rows(self.db, limit, kind)


def job_rows(db: sqlite3.Connection, limit: int, kind: str | None) -> list[dict]:
    if not (1 <= limit <= 100):
        raise QueueError("limit must be 1..100")
    if kind is not None and kind not in TYPED_KINDS:
        raise QueueError("Unknown GPU job kind")
    rows = db.execute("""
        SELECT id,kind,priority,state,attempts,max_attempts,seq,
            strftime('%Y-%m-%dT%H:%M:%fZ',created_at,'unixepoch') AS created_at,
            strftime('%Y-%m-%dT%H:%M:%fZ',updated_at,'unixepoch') AS updated_at
        FROM jobs WHERE ? IS NULL OR kind=? ORDER BY seq DESC LIMIT ?
    """, (kind, kind, limit)).fetchall()
    # Source strings, file paths, error details and tokens never printed.
    return [dict(r) for r in rows]


@contextlib.contextmanager
def worker_lock(state_dir: Path, *, wait: bool = False):
    lock_path = state_dir / "worker.lock"
    if lock_path.is_symlink():
        raise QueueError("Refusing symlink worker lock")
    old = os.umask(0o077)
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    finally:
        os.umask(old)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.geteuid() or (info.st_mode & 0o077):
            raise QueueError("Insecure worker lock permissions")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError as exc:
            raise QueueError("Synthetic worker already running") from exc
        yield
    finally:
        os.close(fd)


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", type=Path, default=DEFAULT_DIR / "queue.sqlite3", help="Private SQLite database path")
    subs = ap.add_subparsers(dest="action", required=True)
    subs.add_parser("status")
    p = subs.add_parser("list")
    p.add_argument("--limit", type=int, default=30)
    p.add_argument("--kind", choices=TYPED_KINDS)
    p = subs.add_parser("submit")
    p.add_argument("--source", required=True, help="Synthetic fixture ID only; not a document path")
    p.add_argument("--priority", type=int, default=0)
    p.add_argument("--max-attempts", type=int, default=3)
    p = subs.add_parser("submit-batch")
    p.add_argument("--prefix", default="fixture-")
    p.add_argument("--count", type=int, default=30)
    p.add_argument("--priority", type=int, default=0)
    p.add_argument("--max-attempts", type=int, default=3)
    p = subs.add_parser("run-synthetic", help="Explicit no-GPU simulation; unknown/active never claim")
    p.add_argument("--activity", choices=("idle", "active", "unknown"), default="unknown")
    p.add_argument("--limit", type=int, default=30)
    p = subs.add_parser("recover", help="Requeue only expired running leases")
    for action in ("cancel", "retry"):
        p = subs.add_parser(action)
        p.add_argument("job_id")
    subs.add_parser("pause")
    subs.add_parser("resume")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.action == "list":
        if not args.db.is_file():
            raise QueueError("Existing job history is unavailable")
        ensure_private_state(args.db)
        with contextlib.closing(sqlite3.connect(args.db.absolute().as_uri() + '?mode=ro', uri=True)) as db:
            db.row_factory = sqlite3.Row
            print(json.dumps(job_rows(db, args.limit, args.kind), sort_keys=True))
        return 0
    with Queue(args.db) as queue:
        if args.action == "status":
            print(json.dumps(queue.summary(), sort_keys=True))
        elif args.action == "submit":
            ident, created = queue.submit(args.source, args.priority, args.max_attempts)
            print(json.dumps({"id": ident, "created": created}))
        elif args.action == "submit-batch":
            if not (1 <= args.count <= 1000):
                raise QueueError("count must be 1..1000")
            rows = queue.submit_batch([f"{args.prefix}{i:04d}" for i in range(1, args.count+1)],
                                      args.priority, args.max_attempts)
            print(json.dumps({"total": len(rows), "created": sum(created for _, created in rows),
                              "reused": sum(not created for _, created in rows)}))
        elif args.action == "run-synthetic":
            if not (1 <= args.limit <= 1000):
                raise QueueError("limit must be 1..1000")
            processed = 0
            with worker_lock(args.db.parent):
                worker = str(uuid.uuid4())
                queue.recover_stale()
                for _ in range(args.limit):
                    row = queue.claim(args.activity, worker)
                    if row is None:
                        break
                    queue.finish(row["id"], worker)
                    processed += 1
            print(json.dumps({"activity_simulated": args.activity, "synthetic_completed": processed}))
        elif args.action == "recover":
            print(json.dumps({"expired_leases_recovered": queue.recover_stale()}))
        elif args.action in ("pause", "resume"):
            queue.set_paused(args.action == "pause")
            print(json.dumps({"paused": queue.paused()}))
        elif args.action in ("cancel", "retry"):
            print(json.dumps({"id": args.job_id, "state": queue.transition(args.job_id, args.action)}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (QueueError, sqlite3.Error, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
