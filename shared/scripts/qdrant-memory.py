#!/usr/bin/env python3
"""Qdrant memory inbox and controlled dispatcher for existing Nexus indexers.

Purpose: let the owner drop UTF-8 .md/.txt files into a local inbox and index
those passages using tensor's Ollama and Nexus's existing Qdrant collection.
Inputs: inbox at ~/qdrant-inbox; optional file or source name (ops/nexus/tensor/
obsidian); local indexers beside this script; existing private Qdrant endpoint.
Outputs: source-linked origin=manual_inbox points and diagnostics. The separate
sync-hermes command indexes conservatively filtered, historical main-profile
compaction findings as origin=hermes_session; it never prunes other origins.
sync-chat selects narrow settled-turn findings with the existing Antigravity
Gemini provider, then embeds/upserts origin=hermes_chat without pruning.
sync-ops reconciles committed ops Markdown using the existing repository
indexer; uncommitted Markdown is skipped until the next scheduled run.
Deletion: inbox reconciliation prunes stale manual_inbox points only, with
empty-inbox and mass-purge guards. No secrets are intentionally emitted to logs.

Credential detection is heuristic and not a comprehensive secrets scanner.
Only put reviewed, non-sensitive text into the inbox; Qdrant stores text payloads.
"""

import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys
import time
import uuid
from collections import Counter
from urllib.request import Request, urlopen

# The remote receiver also imports this file directly via importlib.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from heading_chunk_filter import heading_only, merge_heading_only_chunks
import memory_pipeline_log as pipeline
import hermes_chat_memory as chat
import hermes_atomic_memory as atomic
from tensor_gpu_embedding import writer_embed

HOME = Path('/home/iragonforce')
INBOX = Path(os.environ.get('QDRANT_MEMORY_INBOX', str(HOME / 'qdrant-inbox')))
STATE = Path(os.environ.get('QDRANT_MEMORY_STATE', str(HOME / '.local/state/qdrant-memory')))
INDEXERS = Path(os.environ.get('QDRANT_MEMORY_INDEXERS', str(HOME / 'ops/shared/scripts')))
QDRANT = os.environ.get('QDRANT_MEMORY_QDRANT', 'http://127.0.0.1:6333')
OLLAMA = os.environ.get('QDRANT_MEMORY_OLLAMA', 'http://192.168.1.3:11434')
COLLECTION = 'qdrant_memory'
MODEL = 'qwen3-embedding:8b-fp16'
ORIGIN = 'manual_inbox'
DIMENSIONS = 4096
MAX_FILE_BYTES = 256 * 1024
MAX_CHARS = 2200
BATCH = 3
MARKER = '.qdrant-memory-inbox-v1'
ALLOWED_SUFFIXES = {'.md', '.txt'}
SENSITIVE_NAME = re.compile(r'(?i)(^\.env(?:\.|$)|(?:^|[_.-])(?:secret|token|password|credential|private.?key)(?:[_.-]|$)|\.(?:pem|key|p12|pfx)$)')
SENSITIVE = re.compile(
    r'-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|'
    r'(?i:Authorization\s*:\s*(?:Bearer|Basic)\s+[^\s"\']+)|'
    r'(?i:\b(?:ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|'
    r'AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{24,}|xox[baprs]-[A-Za-z0-9-]{20,}))|'
    r'(?im:^\s*(?:(?:export\s+)?[A-Za-z_][A-Za-z0-9_-]*'
    r'(?:TOKEN|SECRET|PASSWORD|API_KEY|PRIVATE_KEY|ACCESS_KEY|CLIENT_SECRET)'
    r'[A-Za-z0-9_-]*\s*[:=]\s*|'
    r'(?:password|api[_-]?key|client[_-]?secret|access[_-]?token|private[_-]?key)'
    r'\s*:\s*)["\']?[^\s#"\'${}][^\s#"\']{7,})'
)


def request(url, data=None, method=None):
    body = json.dumps(data).encode() if data is not None else None
    req = Request(url, data=body,
                  method=method or ('POST' if body is not None else 'GET'),
                  headers={'Content-Type': 'application/json'})
    with urlopen(req, timeout=150) as res:
        return json.load(res)


def count_origin(origin):
    result = request(f'{QDRANT}/collections/{COLLECTION}/points/count', {
        'filter': {'must': [{'key': 'origin', 'match': {'value': origin}}]},
        'exact': True,
    })
    return result['result']['count']


def verify_collection():
    info = request(f'{QDRANT}/collections/{COLLECTION}')['result']
    config = info['config']['params']['vectors']
    if config.get('size') != DIMENSIONS or config.get('distance') != 'Cosine':
        raise RuntimeError('STOP: unexpected Qdrant vector dimensions/distance')
    if info.get('status') != 'green':
        raise RuntimeError(f'STOP: Qdrant collection is not green: {info.get("status")}')


def existing_points(origin=ORIGIN):
    output, offset = {}, None
    while True:
        req = {
            'limit': 256,
            'with_payload': ['content_sha256', 'source'],
            'with_vector': False,
            'filter': {'must': [{'key': 'origin', 'match': {'value': origin}}]},
        }
        if offset is not None:
            req['offset'] = offset
        page = request(f'{QDRANT}/collections/{COLLECTION}/points/scroll', req)['result']
        for item in page['points']:
            output[str(item['id'])] = item.get('payload', {})
        offset = page.get('next_page_offset')
        if offset is None:
            return output


def init_inbox():
    INBOX.mkdir(mode=0o700, parents=True, exist_ok=True)
    if INBOX.is_symlink() or not INBOX.is_dir():
        raise RuntimeError('STOP: inbox must be a real directory')
    os.chmod(INBOX, 0o700)
    marker = INBOX / MARKER
    if marker.is_symlink():
        raise RuntimeError('STOP: inbox marker must not be a symlink')
    if not marker.exists():
        with marker.open('x', encoding='utf-8') as out:
            out.write('Qdrant manual inbox v1; text files are indexed into qdrant_memory.\n')
        os.chmod(marker, 0o600)
    print(f'PASS: inbox ready: {INBOX}')


def check_inbox():
    if INBOX.is_symlink() or not INBOX.is_dir() or (INBOX / MARKER).is_symlink() or not (INBOX / MARKER).is_file():
        raise RuntimeError(f'STOP: inbox missing or not initialized: {INBOX} (run: qdrant-memory init)')
    if not stat.S_ISDIR(INBOX.stat().st_mode):
        raise RuntimeError('STOP: inbox not a directory')
    if INBOX.stat().st_uid != os.geteuid():
        raise RuntimeError('STOP: inbox not owned by invoking user')
    if INBOX.stat().st_mode & 0o077:
        raise RuntimeError('STOP: inbox permissions are too broad; expected 0700')


def resolve_file(name):
    supplied = Path(name)
    if supplied.is_absolute():
        target = supplied
    elif len(supplied.parts) == 1 and supplied.name not in ('', '.', '..'):
        target = INBOX / supplied
    else:
        raise RuntimeError('STOP: relative file names must be direct children of the inbox')
    if target.parent != INBOX or target.name in ('', '.', '..', MARKER):
        raise RuntimeError('STOP: only direct inbox files are eligible')
    return target


def read_text(path):
    if path.name == MARKER or path.name.startswith('.') or path.suffix.lower() not in ALLOWED_SUFFIXES:
        raise ValueError('not an eligible .md/.txt file')
    if SENSITIVE_NAME.search(path.name):
        raise ValueError('filename suggests credential material')
    if path.is_symlink():
        raise ValueError('symlink not allowed')
    # O_NOFOLLOW plus fstat ensure a symbolic link or FIFO cannot be followed.
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode):
            raise ValueError('not a regular file')
        if before.st_size > MAX_FILE_BYTES:
            raise ValueError(f'file exceeds {MAX_FILE_BYTES} bytes')
        with os.fdopen(fd, 'rb', closefd=False) as src:
            content = src.read(MAX_FILE_BYTES + 1)
        if len(content) > MAX_FILE_BYTES or b'\0' in content:
            raise ValueError('oversized or binary data')
        try:
            text = content.decode('utf-8')
        except UnicodeDecodeError as e:
            raise ValueError('not valid UTF-8') from e
        # A short stability interval avoids indexing a partially copied file.
        time.sleep(0.2)
        after = path.stat(follow_symlinks=False)
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
            after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns
        ):
            raise RuntimeError('file changed while reading; retry next sync')
        if SENSITIVE.search(text):
            raise ValueError('suspected credential; excluded')
        return text
    finally:
        os.close(fd)


def _original_chunks(path, text):
    """Heading-aware chunks, deterministic UUIDs and provenance per passage."""
    heading = path.stem
    buffer, size, start, end, ordinal = [], 0, 1, 1, 0

    def emit():
        nonlocal buffer, size, ordinal
        raw = ''.join(buffer)
        buffer, size = [], 0
        if not raw.strip():
            return None
        payload = {
            'origin': ORIGIN,
            'source': f'qdrant-inbox/{path.name}',
            'file_path': path.name,
            'heading': heading,
            'line_start': start,
            'line_end': end,
            'text': raw,
            'kind': 'user_supplied_text',
            'authority': 'user_supplied_unverified',
            'content_sha256': hashlib.sha256((heading + '\n' + str(start) + '\n' + raw).encode()).hexdigest(),
        }
        point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f'{ORIGIN}:{path.name}:{ordinal}'))
        ordinal += 1
        return point_id, payload

    for lineno, original in enumerate(text.splitlines(keepends=True), 1):
        if path.suffix.lower() == '.md':
            match = re.match(r'^#{1,6}\s+(.+)', original)
            if match:
                item = emit()
                if item is not None:
                    yield item
                heading = match.group(1).strip()
        line = original
        while line:
            if not buffer:
                start = lineno
            take = MAX_CHARS - size
            part, line = line[:take], line[take:]
            buffer.append(part)
            size += len(part)
            end = lineno
            if size == MAX_CHARS:
                item = emit()
                if item is not None:
                    yield item
    item = emit()
    if item is not None:
        yield item


def chunks(path, text):
    original = _original_chunks(path, text)
    if path.suffix.lower() == '.md':
        yield from merge_heading_only_chunks(original, MAX_CHARS)
    else:
        # A hash-prefixed line in plain text is content, not a Markdown heading.
        yield from original


def source_records(specific=None):
    check_inbox()
    candidates = [specific] if specific else sorted(INBOX.iterdir())
    records = []
    selected = 0
    skipped = 0
    for file in candidates:
        if file is None or file.name == MARKER:
            continue
        if not file.exists() and not file.is_symlink():
            if specific:
                # Deletions of previously indexed files are reconciled below.
                continue
            raise RuntimeError(f'STOP: file vanished during inventory: {file.name}')
        if not file.is_file() or file.is_symlink() or file.name.startswith('.') or file.suffix.lower() not in ALLOWED_SUFFIXES:
            skipped += 1
            continue
        try:
            text = read_text(file)
        except ValueError as exc:
            print(f'EXCLUDED {file.name}: {exc}', flush=True)
            skipped += 1
            continue
        selected += 1
        records.extend(chunks(file, text))
    return records, selected, skipped


def upsert(records):
    for start in range(0, len(records), BATCH):
        batch = records[start:start + BATCH]
        inputs = [f'Source: {p["source"]}\nHeading: {p["heading"]}\n{p["text"]}' for _, p in batch]
        embeddings = writer_embed(inputs, lambda values: request(f'{OLLAMA}/api/embed', {
            'model': MODEL, 'input': values, 'keep_alive': '10m',
        })['embeddings'])
        if len(embeddings) != len(batch) or any(len(v) != DIMENSIONS for v in embeddings):
            raise RuntimeError('STOP: unexpected Ollama embedding dimensions/count')
        result = request(f'{QDRANT}/collections/{COLLECTION}/points?wait=true', {
            'points': [
                {'id': pid, 'vector': vector, 'payload': payload}
                for (pid, payload), vector in zip(batch, embeddings)
            ]
        }, method='PUT')
        if result.get('status') != 'ok':
            raise RuntimeError('STOP: Qdrant rejected upsert')
        print(f'upserted={start + len(batch)}/{len(records)}', flush=True)


def delete_stale(ids):
    for start in range(0, len(ids), 100):
        result = request(f'{QDRANT}/collections/{COLLECTION}/points/delete?wait=true', {
            'points': ids[start:start + 100]
        })
        if result.get('status') != 'ok':
            raise RuntimeError('STOP: Qdrant refused stale-point deletion')


def approved_heading_deletions(manifest_path, stale, existing, desired):
    """Require an exact protected manifest for a large manual-inbox prune."""
    if (manifest_path.is_symlink() or not manifest_path.is_file()
            or manifest_path.stat().st_uid != os.geteuid()
            or manifest_path.stat().st_mode & 0o077
            or manifest_path.stat().st_size > 128 * 1024):
        raise RuntimeError('STOP: invalid or unprotected inbox prune manifest')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if set(manifest) != {'origin', 'points'} or manifest['origin'] != ORIGIN:
        raise RuntimeError('STOP: wrong inbox prune origin/schema')
    points = manifest['points']
    if not isinstance(points, list) or not 0 < len(points) <= 500:
        raise RuntimeError('STOP: inbox prune manifest needs 1–500 exact points')
    approved = {}
    for item in points:
        if not isinstance(item, dict) or set(item) != {'id', 'source', 'content_sha256'}:
            raise RuntimeError('STOP: malformed inbox prune item')
        pid, source, digest = item['id'], item['source'], item['content_sha256']
        if not all(isinstance(x, str) for x in (pid, source, digest)):
            raise RuntimeError('STOP: invalid inbox prune item')
        try:
            if str(uuid.UUID(pid)) != pid or len(digest) != 64:
                raise ValueError('invalid id or hash')
            int(digest, 16)
        except ValueError as exc:
            raise RuntimeError('STOP: invalid inbox prune ID/hash') from exc
        if (pid in approved or pid in desired or pid not in existing
                or existing[pid].get('source') != source
                or existing[pid].get('content_sha256') != digest
                or not source.startswith('qdrant-inbox/')
                or source == 'qdrant-inbox/'):
            raise RuntimeError('STOP: inbox prune source/hash/ID mismatch')
        approved[pid] = item
    if set(approved) != set(stale):
        raise RuntimeError('STOP: inbox stale IDs differ from reviewed manifest')
    for index in range(0, len(stale), 100):
        batch = stale[index:index + 100]
        live = request(f'{QDRANT}/collections/{COLLECTION}/points', {
            'ids': batch, 'with_payload': True, 'with_vector': False,
        })['result']
        if len(live) != len(batch):
            raise RuntimeError('STOP: inbox prune point missing')
        for point in live:
            pid, payload = str(point['id']), point['payload']
            item = approved.get(pid)
            if (item is None or payload.get('origin') != ORIGIN
                    or payload.get('source') != item['source']
                    or payload.get('content_sha256') != item['content_sha256']
                    or not heading_only(payload.get('text', ''))):
                raise RuntimeError('STOP: inbox prune point changed or substantive')


def update_inbox(specific=None, dry_run=False, allow_empty=False, prune_manifest=None):
    records, files, excluded = source_records(specific)
    if len(records) > 5000:
        raise RuntimeError('STOP: more than 5000 inbox passages; review before indexing')
    if len(records) != len({pid for pid, _ in records}):
        raise RuntimeError('STOP: duplicate inbox point IDs')
    print(f'INBOX files={files} excluded={excluded} passages={len(records)} mode={"dry-run" if dry_run else "apply"}', flush=True)
    if dry_run:
        print('DRY RUN: no embeddings or Qdrant writes', flush=True)
        return
    verify_collection()
    existing = existing_points()
    if specific:
        source = f'qdrant-inbox/{specific.name}'
        existing = {pid: p for pid, p in existing.items() if p.get('source') == source}
    desired = {pid for pid, _ in records}
    stale = sorted(set(existing) - desired)
    changed = [(pid, p) for pid, p in records if existing.get(pid, {}).get('content_sha256') != p['content_sha256']]
    print(f'existing={len(existing)} changed/new={len(changed)} stale={len(stale)}', flush=True)
    if not specific and len(existing) and not files and not allow_empty:
        raise RuntimeError('STOP: inbox is empty; refusing to remove all records without --allow-empty')
    if prune_manifest is not None:
        approved_heading_deletions(prune_manifest, stale, existing, desired)
    max_prune = max(25, len(existing) // 10)
    if len(stale) > max_prune and not allow_empty and prune_manifest is None:
        raise RuntimeError(f'STOP: {len(stale)} stale points exceeds safe pruning threshold {max_prune}')
    upsert(changed)
    if stale:
        if prune_manifest is not None:
            approved_heading_deletions(prune_manifest, stale, existing_points(), desired)
        delete_stale(stale)
    after = existing_points()
    if specific:
        after = {pid: p for pid, p in after.items() if p.get('source') == f'qdrant-inbox/{specific.name}'}
    if set(after) != desired:
        raise RuntimeError(f'STOP: expected {len(desired)} inbox records for selected scope; found {len(after)}')
    print(f'PASS: inbox indexed {len(desired)} passages; removed {len(stale)} obsolete manual_inbox points', flush=True)


def subprocess_index(cmd, dry_run):
    print('RUN:', ' '.join(str(p) for p in cmd), flush=True)
    subprocess.run(cmd, check=True)


def ops_docs_root():
    raw = os.environ.get('QDRANT_MEMORY_OPS_DOCS_ROOT')
    root = Path(raw) if raw else HOME / 'ops'
    if not root.is_absolute() or root.is_symlink() or root.resolve() != root:
        raise RuntimeError('unsafe Ops document root')
    return root


OPS_REMOTES = {'https://github.com/iragonforce/ops', 'git@github.com:iragonforce/ops',
               'ssh://git@github.com/iragonforce/ops'}


def refresh_ops_docs(*, check_only=False):
    if 'QDRANT_MEMORY_OPS_DOCS_ROOT' not in os.environ:
        return
    if (ops_docs_root() != HOME / 'worktrees/ops/qdrant-published-docs' or
            ops_git('symbolic-ref', 'HEAD').strip() != b'refs/heads/runtime/qdrant-published-docs' or
            ops_git('remote', 'get-url', 'origin').decode().strip().removesuffix('.git') not in OPS_REMOTES or
            ops_git('status', '--porcelain', '--untracked-files=all') or ops_markdown_dirty()):
        raise RuntimeError('STOP: untrusted or dirty published document tree')
    ref = 'refs/remotes/origin/consolidate'
    if not check_only:
        ops_git('fetch', '--no-tags', '--quiet', 'origin', 'refs/heads/consolidate:' + ref)
        ops_git('merge', '--ff-only', ref)
    if ops_git('rev-parse', 'HEAD') != ops_git('rev-parse', ref) or ops_markdown_dirty():
        raise RuntimeError('STOP: published snapshot is stale')


def update_ops(dry_run):
    indexer = INDEXERS / 'homelab-index-ops.py'
    spec = importlib.util.spec_from_file_location('qdrant_ops_indexer', indexer)
    if not spec or not spec.loader:
        raise RuntimeError(f'STOP: could not read indexer {indexer}')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if module.COLLECTION != COLLECTION or module.QDRANT != QDRANT:
        raise RuntimeError('STOP: ops indexer Qdrant collection/endpoint differs from memory configuration')
    if not dry_run:
        verify_collection()
        old = existing_points('ops')
        new_ids = {pid for pid, _ in module.chunks(ops_docs_root())}
        if not new_ids:
            raise RuntimeError('STOP: ops chunk scan empty')
        stale = set(old) - new_ids
        threshold = max(25, len(old) // 10)
        print(f'ops preflight: existing={len(old)} desired={len(new_ids)} stale={len(stale)} max_stale={threshold}')
        if len(stale) > threshold:
            raise RuntimeError('STOP: ops indexer would delete too many previous points; review before applying')
    subprocess_index([sys.executable, '-u', str(indexer), '--root', str(ops_docs_root()),
                      '--dry-run' if dry_run else '--apply'], dry_run)


def ops_git(*args):
    root = ops_docs_root()
    try:
        result = subprocess.run(['git', '--no-optional-locks', '-C', str(root), *args],
                                capture_output=True, timeout=20)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError('STOP: ops Git preflight timed out; no Markdown indexed') from error
    if result.returncode:
        # Git diagnostics can expose private paths; never forward stderr.
        raise RuntimeError('STOP: ops Git preflight failed; no Markdown indexed')
    return result.stdout


def ops_markdown_dirty():
    return bool(ops_git('status', '--porcelain=v1', '-z', '--untracked-files=all', '--', '*.md') or
                ops_git('ls-files', '--others', '--ignored', '--exclude-standard', '-z', '--', '*.md'))


def validate_ops_checkout():
    root = ops_docs_root()
    if Path(os.fsdecode(ops_git('rev-parse', '--show-toplevel')).strip()).resolve() != root.resolve():
        raise RuntimeError('STOP: ops checkout root differs; no Markdown indexed')


def show_ops_readiness():
    validate_ops_checkout()
    refresh_ops_docs(check_only=True)
    head = ops_git('rev-parse', 'HEAD').decode('ascii').strip()
    if ops_markdown_dirty():
        print(f'OPS {head}: uncommitted Markdown; retry after commit')
        return 2
    print(f'OPS {head}: eligible for local Markdown reconciliation')
    return 0


def sync_ops(dry_run=False):
    validate_ops_checkout()
    refresh_ops_docs(check_only=dry_run)
    # The indexer reads working-tree Markdown, not Git blobs. Do not publish
    # uncommitted or untracked project drafts into the public search index.
    if ops_markdown_dirty():
        print('OPS SKIP: uncommitted Markdown; retry after commit', flush=True)
        return
    head = ops_git('rev-parse', 'HEAD')
    update_ops(dry_run)
    if not dry_run and (ops_git('rev-parse', 'HEAD') != head or ops_markdown_dirty()):
        raise RuntimeError('STOP: ops Markdown or HEAD changed during indexing; retry')


def update_repo(source, dry_run):
    subprocess_index([
        sys.executable, '-u', str(INDEXERS / 'git-snapshot-index.py'),
        '--dry-run' if dry_run else '--apply', '--repo', source,
    ], dry_run)


def update_obsidian(dry_run):
    subprocess_index([
        sys.executable, '-u', str(INDEXERS / 'obsidian-index.py'),
        '--dry-run' if dry_run else '--apply',
    ], dry_run)


def lock():
    if STATE.is_symlink():
        raise RuntimeError('STOP: state directory must not be a symlink')
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    if STATE.stat().st_uid != os.geteuid():
        raise RuntimeError('STOP: state directory owner differs')
    os.chmod(STATE, 0o700)
    fd = os.open(STATE / 'index.lock', os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise RuntimeError('STOP: another qdrant-memory update is running')
    return fd


def show_status():
    verify_collection()
    for origin in ('ops', 'git_history', 'obsidian_history', 'git_repo_snapshot', ORIGIN, 'hermes_session', chat.ORIGIN, atomic.ORIGIN):
        print(f'{origin}: {count_origin(origin)}')
    print(f'inbox: {INBOX}')


def load_exporter():
    path = INDEXERS / 'hermes-compaction-export.py'
    spec = importlib.util.spec_from_file_location('hermes_compaction_export', path)
    if not spec or not spec.loader:
        raise RuntimeError('STOP: missing Hermes compaction exporter')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def checkpoint_read():
    path = STATE / 'hermes-compaction-checkpoint.json'
    if path.is_symlink():
        raise RuntimeError('STOP: checkpoint symlink')
    if not path.exists():
        return {'version': 1, 'processed': {}}
    if path.stat().st_mode & 0o077 or not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise RuntimeError('STOP: checkpoint permissions too broad')
    value = json.loads(path.read_text(encoding='utf-8'))
    if value.get('version') not in (1, 2) or not isinstance(value.get('processed'), dict):
        raise RuntimeError('STOP: incompatible checkpoint')
    if any(not isinstance(k, str) or type(v) not in (str, int)
           for k, v in value['processed'].items()):
        raise RuntimeError('STOP: invalid checkpoint entries')
    if value['version'] == 2 and value.get('sha256') != checkpoint_hash(value['processed']):
        raise RuntimeError('STOP: checkpoint integrity mismatch')
    return value


def checkpoint_hash(processed):
    return hashlib.sha256(json.dumps(processed, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def checkpoint_write(value):
    path = STATE / 'hermes-compaction-checkpoint.json'
    tmp = STATE / 'hermes-compaction-checkpoint.tmp'
    value['version'] = 2
    value['sha256'] = checkpoint_hash(value['processed'])
    if tmp.exists() or tmp.is_symlink():
        info = tmp.lstat()
        if tmp.is_symlink() or not tmp.is_file() or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise RuntimeError('STOP: unsafe interrupted checkpoint staging file')
        # The exclusive process lock proves this is an orphan of a killed run.
        tmp.unlink()
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
        directory = os.open(STATE, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if tmp.exists():
            tmp.unlink()


def sync_hermes(dry_run=False, limit=None):
    """Idempotent main-profile reconciliation; no implicit deletion or DB writes."""
    exporter = load_exporter()
    database = Path(os.environ.get('QDRANT_MEMORY_HERMES_DB', '/opt/data/state.db'))
    repository = Path(os.environ.get('QDRANT_MEMORY_OPS', '/opt/data/workspace/ops'))
    if database.is_symlink() or not database.is_file():
        raise RuntimeError('STOP: main Hermes session database missing or linked')
    if not (repository / '.git').exists():
        raise RuntimeError('STOP: public ops checkout missing')
    _, candidates = exporter.fetch_candidates(database, strict=False)
    scanner_path = INDEXERS / 'git-snapshot-index.py'
    scanner_spec = importlib.util.spec_from_file_location('git_snapshot_scanner', scanner_path)
    if scanner_spec is None or scanner_spec.loader is None:
        raise RuntimeError('STOP: missing Git credential scanner')
    scanner = importlib.util.module_from_spec(scanner_spec)
    scanner_spec.loader.exec_module(scanner)
    scanners = (SENSITIVE, scanner.SENSITIVE)
    dates = exporter.observation_dates(database)
    if dry_run:
        checkpoint = {'version': 1, 'processed': {}}
        existing = {}
    else:
        verify_collection()
        checkpoint = checkpoint_read()
        existing = existing_points('hermes_session')
    counts = Counter()
    seen = {p.get('content_sha256') for p in existing.values()}
    for parent, child, message_id, content in candidates[:limit]:
        records, rejected = exporter.build_findings((parent, child, message_id, content), repository, scanners)
        counts.update(rejected)
        fresh = []
        for pid, payload in records:
            payload['observed_at'] = dates.get(parent)
            if payload['content_sha256'] in seen and pid not in existing:
                counts['duplicate'] += 1
                continue
            seen.add(payload['content_sha256'])
            if existing.get(pid, {}).get('content_sha256') != payload['content_sha256']:
                fresh.append((pid, payload))
        counts['eligible'] += len(records)
        counts['new_or_changed'] += len(fresh)
        if not dry_run:
            upsert(fresh)
            if fresh:
                observed = existing_points('hermes_session')
                if any(observed.get(pid, {}).get('content_sha256') != payload['content_sha256']
                       for pid, payload in fresh):
                    raise RuntimeError('STOP: Hermes point readback differs; checkpoint not advanced')
            for pid, payload in fresh:
                existing[pid] = payload
            checkpoint['processed'][parent] = message_id
            checkpoint_write(checkpoint)
        counts['processed'] += 1
    print('HERMES ' + ' '.join(f'{k}={v}' for k, v in sorted(counts.items())), flush=True)
    if dry_run:
        print('DRY RUN: no embeddings, Qdrant writes or checkpoint writes', flush=True)

def chat_checkpoint_read():
    path = STATE / 'hermes-chat-checkpoint.json'
    if path.is_symlink():
        raise RuntimeError('STOP: chat checkpoint symlink')
    if not path.exists():
        return None
    info = path.stat()
    if not path.is_file() or info.st_uid != os.geteuid() or info.st_mode & 0o077 or info.st_size > 4096:
        raise RuntimeError('STOP: unsafe chat checkpoint')
    value = json.loads(path.read_text(encoding='utf-8'))
    if (set(value) != {'version', 'last_id', 'sha256'} or value['version'] != 1
            or type(value['last_id']) is not int or value['last_id'] < 0
            or value['sha256'] != hashlib.sha256(str(value['last_id']).encode()).hexdigest()):
        raise RuntimeError('STOP: chat checkpoint integrity mismatch')
    return value['last_id']

def chat_checkpoint_write(last_id):
    path = STATE / 'hermes-chat-checkpoint.json'
    tmp = STATE / 'hermes-chat-checkpoint.tmp'
    if path.is_symlink():
        raise RuntimeError('STOP: chat checkpoint symlink')
    if tmp.exists() or tmp.is_symlink():
        info = tmp.lstat()
        if tmp.is_symlink() or not tmp.is_file() or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise RuntimeError('STOP: unsafe interrupted chat checkpoint')
        # The exclusive index.lock makes a private leftover a killed-run artifact.
        tmp.unlink()
    value = {'version': 1, 'last_id': last_id,
             'sha256': hashlib.sha256(str(last_id).encode()).hexdigest()}
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as out:
            json.dump(value, out, sort_keys=True)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
        directory = os.open(STATE, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if tmp.exists():
            tmp.unlink()

def closed_checkpoint_read():
    path = STATE / 'hermes-closed-chat-checkpoint.json'
    if path.is_symlink():
        raise RuntimeError('STOP: closed-chat checkpoint symlink')
    if not path.exists():
        return None
    info = path.stat()
    if not path.is_file() or info.st_uid != os.geteuid() or info.st_mode & 0o077 or info.st_size > 4096:
        raise RuntimeError('STOP: unsafe closed-chat checkpoint')
    value = json.loads(path.read_text(encoding='utf-8'))
    if set(value) != {'version', 'cursor', 'sha256'} or value['version'] != 1:
        raise RuntimeError('STOP: closed-chat checkpoint integrity mismatch')
    cursor = value['cursor']
    if (not isinstance(cursor, list) or len(cursor) != 3
            or type(cursor[0]) not in (float, int) or cursor[0] < 0
            or not isinstance(cursor[1], str) or type(cursor[2]) is not int
            or cursor[2] < 0 or cursor[2] > chat.FINISHED_SESSION
            or hashlib.sha256(json.dumps(cursor).encode()).hexdigest() != value['sha256']):
        raise RuntimeError('STOP: closed-chat checkpoint integrity mismatch')
    return tuple(cursor)

def closed_checkpoint_write(cursor):
    path = STATE / 'hermes-closed-chat-checkpoint.json'
    tmp = STATE / 'hermes-closed-chat-checkpoint.tmp'
    if path.is_symlink() or tmp.is_symlink():
        raise RuntimeError('STOP: closed-chat checkpoint symlink')
    if tmp.exists():
        info = tmp.stat()
        if not tmp.is_file() or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise RuntimeError('STOP: unsafe interrupted closed-chat checkpoint')
        tmp.unlink()
    encoded = json.dumps(cursor)
    value = {'version': 1, 'cursor': cursor,
             'sha256': hashlib.sha256(encoded.encode()).hexdigest()}
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as out:
            json.dump(value, out, sort_keys=True)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
        directory = os.open(STATE, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if tmp.exists():
            tmp.unlink()

def sync_chat(*, dry_run=False, bootstrap=False, limit=12):
    """Forward-only closed default-profile sessions; no transcript staging."""
    database = Path(os.environ.get('QDRANT_MEMORY_HERMES_DB', '/opt/data/state.db'))
    if database.is_symlink() or not database.is_file() or not 1 <= limit <= 30:
        raise RuntimeError('STOP: invalid Hermes chat database or limit')
    cursor = closed_checkpoint_read()
    if bootstrap:
        if cursor is not None or dry_run:
            raise RuntimeError('STOP: bootstrap requires a missing checkpoint and apply mode')
        cursor = (time.time(), '', chat.FINISHED_SESSION)
        closed_checkpoint_write(cursor)
        print('CHAT bootstrap_closed (forward-only; no historical chat sent to model)', flush=True)
        return
    if cursor is None:
        raise RuntimeError('STOP: chat checkpoint missing; explicit --bootstrap required')
    turns = chat.closed_turns(database, cursor, limit=limit)
    if dry_run:
        candidates = sum(turn is not None for turn, _ in turns)
        print(f'CHAT dry_run candidates={candidates}; no model/embedding/Qdrant writes', flush=True)
        return
    verify_collection()
    scanner_path = INDEXERS / 'git-snapshot-index.py'
    spec = importlib.util.spec_from_file_location('git_snapshot_chat_scanner', scanner_path)
    if not spec or not spec.loader:
        raise RuntimeError('STOP: missing Git credential scanner')
    scanner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scanner)
    scanners = (SENSITIVE, scanner.SENSITIVE)
    existing = existing_points(chat.ORIGIN)
    seen = {p.get('content_sha256') for p in existing.values()}
    seen.update(p.get('content_sha256') for p in existing_points('hermes_session').values())
    counts = Counter()
    for turn, position in turns:
        if turn is None:
            closed_checkpoint_write(position)
            continue
        answer_id, _, _, user, answer, _, _ = turn
        if not chat.safe_pair(user, answer, scanners):
            counts['skipped_input'] += 1
            records = []
        else:
            try:
                facts = chat.select_facts(user, answer)
            except Exception as exc:
                # Provider errors can include private prompt excerpts; never
                # send their messages or chained tracebacks to journalctl.
                raise RuntimeError(f'STOP: chat selector failed ({type(exc).__name__}); cursor unchanged') from None
            records = chat.build_records(turn, facts, scanners)
            counts['selected'] += len(records)
        fresh = []
        for pid, payload in records:
            # Closed sessions may contain turns selected under the previous
            # settled-turn cursor. Preserve those exact IDs and their payloads.
            if pid in existing:
                counts['already_present'] += 1
                continue
            content_hash = payload['content_sha256']
            if content_hash in seen and pid not in existing:
                counts['duplicate'] += 1
                continue
            seen.add(content_hash)
            if existing.get(pid, {}).get('content_sha256') != content_hash:
                fresh.append((pid, payload))
        upsert(fresh)
        if fresh:
            observed = existing_points(chat.ORIGIN)
            if any(observed.get(pid, {}).get('content_sha256') != payload['content_sha256']
                   for pid, payload in fresh):
                raise RuntimeError('STOP: chat point readback differs; checkpoint not advanced')
            for pid, payload in fresh:
                existing[pid] = payload
        closed_checkpoint_write(position)
        counts['processed'] += 1
        counts['new_or_changed'] += len(fresh)
    print('CHAT ' + ' '.join(f'{k}={v}' for k, v in sorted(counts.items())), flush=True)


def sync_atomic(*, discover, limit, defer_gemini=False, wait_pending=0, deterministic_only=False):
    """Reconcile independent durable tasks even if the public Git fetch fails."""
    metrics = {}
    if deterministic_only:
        atomic.write_once(STATE, 'deterministic-only', True)
        defer_gemini = True
        if STATE == Path('/opt/data/state/qdrant-memory') and os.getuid() == 10000:
            import embedding_activity as activity
            home = activity.profile('nexus')
            try:
                activity.settings(home, 'nexus')
                since = int((home / 'embedding-agent.json').stat().st_mtime)
                lines = pipeline.entries(STATE, hours=48, since=since)
                activity.recover_queries(home, map(pipeline.parse, lines))
                activity.request_flush('nexus')
            except (OSError, ValueError, sqlite3.Error) as exc:
                metrics['activity_error'] = type(exc).__name__
    if discover:
        try:
            metrics['reports_queued'] = atomic.discover_reports(atomic.DEFAULT_REPO, STATE, refresh=True, deterministic_only=deterministic_only)
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            metrics['report_discovery_error'] = type(exc).__name__
    projects = {}
    try:
        projects = atomic.registered_projects(atomic.DEFAULT_REPO, STATE)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        metrics['project_registry_error'] = type(exc).__name__
    if discover:
        metrics['projects'] = {}
        for name, project in projects.items():
            try:
                atomic.refresh_project(project)
                queued = atomic.discover_project(project, STATE, deterministic_only=deterministic_only)
                metrics['projects'][name] = {'branch': project.branch, 'revision': project.revision(),
                                             'sources_queued': queued}
            except (OSError, subprocess.SubprocessError, ValueError) as exc:
                metrics['projects'][name] = {'error': type(exc).__name__}
    # Tensor indexing and verification use separate durable jobs. Revisit
    # them promptly when the queue is moving; never re-fetch Git during a retry.
    totals = Counter()
    remaining = wait_pending
    while True:
        result = atomic.reconcile(atomic.DEFAULT_REPO, STATE, request, QDRANT, limit=limit,
                                  projects=projects, defer_gemini=defer_gemini)
        totals.update({key: value for key, value in result.items()
                       if key not in ('pending', 'deferred_gemini', 'deferred_project')})
        if not result.get('pending') or remaining <= 0:
            break
        delay = min(10, remaining)
        time.sleep(delay)
        remaining -= delay
    metrics.update(totals)
    for key in ('pending', 'deferred_gemini', 'deferred_project'):
        if key in result or (key == 'pending' and remaining != wait_pending):
            metrics[key] = result.get(key, 0)
    print('ATOMIC ' + json.dumps(metrics, sort_keys=True), flush=True)


def audit_memory(args):
    from hermes_memory_audit import run_audit

    def review(instructions, data):
        usage = {}
        response = chat.gemini_json(instructions, data, usage=usage)
        return response, usage

    metrics = run_audit(request=request, qdrant=QDRANT, collection=COLLECTION,
                        state_dir=STATE, ops_repo=atomic.DEFAULT_REPO, limit=args.limit,
                        model_limit=args.model_limit, gemini=review,
                        public_allowed=lambda text: atomic.safe_public(text) and not SENSITIVE.search(text),
                        apply_ids=args.supersede, new_cycle=args.new_cycle,
                        review_verified=args.review_verified)
    print('AUDIT ' + json.dumps(metrics, sort_keys=True), flush=True)
    return 2 if metrics.get('model_status') in ('provider_error', 'invalid_response') else 0


def deferred_atomic(args):
    name = args.manifest
    if name and not re.fullmatch('[a-z0-9][a-z0-9-]{0,45}', name):
        raise ValueError('invalid manifest name')
    change = args.apply or args.restore
    if change and (not name or not args.sha256 or not args.expect or args.before):
        raise ValueError('manifest, count and digest required')
    archive = atomic.retirement_dir(STATE) if name else None
    def scan(before):
        return atomic.deferred_rows(atomic.DEFAULT_REPO, STATE, atomic.registered_projects(atomic.DEFAULT_REPO, STATE),
                                    before, request, f'{QDRANT}/collections/{COLLECTION}')
    if change:
        manifest = json.loads(atomic.read_private(archive, name + '.json'))
        rows = manifest['rows']
        if len(rows) != args.expect or atomic.manifest_digest(rows) != args.sha256:
            raise ValueError('manifest changed')
        if args.apply:
            active = {r['task_id']: r for r in scan(manifest['before'])}
            for row in rows:
                tid = row['task_id']
                if (STATE / 'atomic-memory' / (tid + '.request')).exists() and active.get(tid) != row:
                    raise ValueError('eligibility changed')
        atomic.move_deferred(STATE, rows, restore=args.restore)
    else:
        before = args.before or atomic.datetime.now(atomic.timezone.utc).isoformat()
        rows = scan(before)
        if name:
            manifest = dict(before=before, rows=rows)
            if not atomic.write_once(archive, name + '.json', manifest):
                if json.loads(atomic.read_private(archive, name + '.json')) != manifest:
                    raise ValueError('manifest exists with different contents')
    return dict(count=len(rows), sha256=atomic.manifest_digest(rows),
                groups=dict(Counter(r['repository'] + ':' + r['trigger'] for r in rows)))


def project_coverage(args):
    projects = atomic.registered_projects(atomic.DEFAULT_REPO, STATE)
    project = projects.get(args.repository)
    if not project or project.revision() != args.revision:
        raise ValueError('registered published tip required')
    names = atomic.git(project.repo, 'ls-tree', '-r', '--name-only', '-z', args.revision,
                       '--', 'docs/current').decode().split('\0')
    rows = [atomic.coverage(project, name, args.revision, request, f'{QDRANT}/collections/{COLLECTION}')
            for name in names if name.endswith('.md')]
    eligible = sum(row['eligible'] for row in rows)
    missing = sum(len(row['missing']) for row in rows)
    conflicts = sum(len(row['conflicts']) for row in rows)
    requests = []
    if args.apply:
        if conflicts or missing != args.expect_missing or project.revision() != args.revision:
            raise ValueError('coverage changed or conflicted; review before queuing')
        for row in rows:
            if row['missing']:
                requests.append(atomic.enqueue(project.repo, STATE, row['source'], trigger='project_report',
                                               revision=args.revision, project=project, repair=True))
    return dict(repository=args.repository, branch=project.branch, revision=args.revision,
                eligible=eligible, present=eligible - missing - conflicts, missing=missing,
                conflicts=conflicts, by_source=rows, requests=requests)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='cmd', required=True)
    deferred = sub.add_parser('deferred-atomic', help='Review or reversibly retire exact deferred requests')
    deferred.add_argument('--before')
    deferred.add_argument('--manifest')
    deferred.add_argument('--sha256')
    deferred.add_argument('--expect', type=int)
    operation = deferred.add_mutually_exclusive_group()
    operation.add_argument('--apply', action='store_true')
    operation.add_argument('--restore', action='store_true')
    cov = sub.add_parser('project-coverage', help='Compare published current facts to exact Qdrant records')
    cov.add_argument('--repository', required=True)
    cov.add_argument('--revision', required=True)
    cov.add_argument('--expect-missing', type=int)
    cov.add_argument('--apply', action='store_true')
    sub.add_parser('init', help='Initialize the private watched inbox with a marker')
    sub.add_parser('status', help='Display Qdrant point counts by origin')
    sub.add_parser('ops-readiness', help='Check local ops Markdown eligibility without running reconciliation')
    log_parser = sub.add_parser('pipeline-log', help='Read the private Nexus Qdrant pipeline audit')
    log_mode = log_parser.add_mutually_exclusive_group()
    log_mode.add_argument('--initialize', action='store_true', help='Enable the private audit directory')
    log_mode.add_argument('--summary', action='store_true', help='Count observed outcomes in the retained window')
    log_mode.add_argument('--trace', metavar='ID', help='Follow a lookup, request, job or point identifier')
    log_mode.add_argument('--tensor-job', metavar='BROKER_ID', help='Resolve a Tensor receipt on the Nexus host')
    log_parser.add_argument('--hours', type=int, choices=range(1, 721), metavar='1..720', default=24)
    log_parser.add_argument('--since', metavar='TIMESTAMP', help='Limit the window to an ISO time with timezone')
    log_parser.add_argument('--limit', type=int, choices=range(1, 2001), metavar='1..2000', default=100)
    hermes_parser = sub.add_parser('sync-hermes', help='Reconcile historical main-profile compaction findings')
    hermes_parser.add_argument('--dry-run', action='store_true')
    hermes_parser.add_argument('--limit', type=int, help='Pilot only the first N completed compactions')
    chat_parser = sub.add_parser('sync-chat', help='Select findings from explicitly closed default-profile sessions (no raw transcript stored)')
    chat_parser.add_argument('--bootstrap', action='store_true', help='Start a forward-only closed-session cursor without inference/writes')
    chat_parser.add_argument('--dry-run', action='store_true', help='Count eligible turns without model, embedding or Qdrant writes')
    chat_parser.add_argument('--limit', type=int, default=12, help='Maximum settled chat turns per invocation (1–30)')
    atomic_parser = sub.add_parser('sync-atomic', help='Reconcile durable Git-backed feature-memory requests')
    atomic_parser.add_argument('--discover-reports', action='store_true', help='Queue published project reports and verified current documents')
    atomic_parser.add_argument('--deterministic-only', action='store_true', help='Only queue explicit verified Git facts and enable reference-only lifecycle capture')
    atomic_parser.add_argument('--defer-gemini', action='store_true', help='Preserve model-only work while indexing verified Git findings')
    atomic_parser.add_argument('--wait-pending', type=int, choices=range(181), metavar='0..180', default=0,
                               help='Retry pending embedding receipts within this sleep budget in seconds')
    atomic_parser.add_argument('--limit', type=int, choices=range(1, 13), default=3)
    report_parser = sub.add_parser('queue-report', help='Queue an exact published Ops Markdown source')
    report_parser.add_argument('path')
    audit_parser = sub.add_parser('audit', help='Review bounded all-origin Qdrant pages against public Git')
    audit_parser.add_argument('--limit', type=int, default=128)
    audit_parser.add_argument('--model-limit', type=int, default=8)
    audit_parser.add_argument('--review-verified', action='store_true',
                              help='Also submit exact public matches for the initial factual review')
    audit_parser.add_argument('--new-cycle', action='store_true', help='Begin a new sweep after the previous sweep finishes')
    audit_parser.add_argument('--supersede', action='append', default=[], metavar='POINT_ID[=REPLACEMENT_ID]',
                              help='Apply an independently verified same-source exact-ID supersession')
    ops_parser = sub.add_parser('sync-ops', help='Reconcile committed ops Markdown without indexing uncommitted drafts')
    ops_parser.add_argument('--dry-run', action='store_true')
    inbox_parser = sub.add_parser('sync-inbox', help='Reconcile the entire inbox; including deletions')
    inbox_parser.add_argument('--dry-run', action='store_true')
    inbox_parser.add_argument('--allow-empty', action='store_true', help='Explicitly allow an emptied inbox / large prune')
    inbox_parser.add_argument('--prune-manifest', type=Path,
                              help='Protected exact-ID manifest for a reviewed heading-only migration')
    update_parser = sub.add_parser('update', help='Index one inbox file or named source')
    update_parser.add_argument('target', help='inbox filename/path, ops, nexus, tensor, obsidian, or all')
    update_parser.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    if args.cmd == 'sync-inbox' and args.prune_manifest and (args.dry_run or args.allow_empty):
        ap.error('--prune-manifest requires apply mode without --allow-empty')
    if args.cmd == 'deferred-atomic':
        if args.manifest or args.apply or args.restore:
            with os.fdopen(lock(), 'r+'):
                result = deferred_atomic(args)
        else:
            result = deferred_atomic(args)
        print(json.dumps(result, sort_keys=True))
        return
    if args.cmd == 'project-coverage':
        if args.apply:
            with os.fdopen(lock(), 'r+'):
                result = project_coverage(args)
        else:
            result = project_coverage(args)
        print(json.dumps(result, sort_keys=True))
        return
    if args.cmd == 'init':
        init_inbox()
        return
    if args.cmd == 'status':
        show_status()
        return
    if args.cmd == 'pipeline-log':
        if args.initialize:
            print(pipeline.initialize())
            return
        if args.tensor_job:
            try:
                print(json.dumps(pipeline.tensor_receipt(args.tensor_job)))
            except ValueError as exc:
                ap.error(str(exc))
            except sqlite3.Error:
                ap.error('Nexus broker receipt database unavailable; run on Nexus host with authorized access')
            return
        try:
            rows = pipeline.entries(hours=args.hours, since=pipeline.parse_since(args.since) if args.since else None)
        except ValueError as exc:
            ap.error(str(exc))
        if args.summary:
            print(json.dumps(pipeline.summary(rows), indent=2))
            return
        if args.trace:
            try:
                rows = pipeline.trace(rows, args.trace)
            except ValueError as exc:
                ap.error(str(exc))
        if not rows:
            print('No retained pipeline events in the requested window.')
        for row in rows[-args.limit:]:
            print(row)
        return
    if args.cmd == 'queue-report':
        print(atomic.enqueue(atomic.DEFAULT_REPO, STATE, args.path, trigger='project_report'))
        return
    if args.cmd == 'ops-readiness':
        return show_ops_readiness()
    if args.cmd == 'sync-hermes' and args.dry_run:
        sync_hermes(dry_run=True, limit=args.limit)
        return
    if args.cmd == 'sync-chat' and args.dry_run:
        sync_chat(dry_run=True, limit=args.limit)
        return
    if args.cmd == 'sync-inbox' and args.dry_run:
        update_inbox(dry_run=True, allow_empty=args.allow_empty)
        return
    if args.cmd == 'sync-ops' and args.dry_run:
        sync_ops(dry_run=True)
        return
    if args.cmd == 'update' and args.dry_run:
        run_update(args.target, dry_run=True)
        return
    if args.cmd == 'audit' and not args.supersede:
        return audit_memory(args)
    with os.fdopen(lock(), 'r+') as _held_lock:
        if args.cmd == 'sync-inbox':
            update_inbox(allow_empty=args.allow_empty, prune_manifest=args.prune_manifest)
        elif args.cmd == 'sync-hermes':
            sync_hermes(limit=args.limit)
        elif args.cmd == 'sync-chat':
            sync_chat(bootstrap=args.bootstrap, limit=args.limit)
        elif args.cmd == 'audit':
            return audit_memory(args)
        elif args.cmd == 'sync-atomic':
            sync_atomic(discover=args.discover_reports, limit=args.limit, defer_gemini=args.defer_gemini,
                        wait_pending=args.wait_pending, deterministic_only=args.deterministic_only)
        elif args.cmd == 'sync-ops':
            sync_ops()
        elif args.cmd == 'update':
            run_update(args.target, dry_run=False)


def run_update(target, dry_run):
    if target == 'ops':
        update_ops(dry_run)
    elif target in ('nexus', 'tensor'):
        update_repo(target, dry_run)
    elif target == 'obsidian':
        update_obsidian(dry_run)
    elif target == 'all':
        update_ops(dry_run)
        for name in ('nexus', 'tensor'):
            update_repo(name, dry_run)
        update_obsidian(dry_run)
        update_inbox(dry_run=dry_run)
    else:
        update_inbox(specific=resolve_file(target), dry_run=dry_run)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (RuntimeError, OSError, ValueError, KeyError) as error:
        print(f'ERROR: {error}', file=sys.stderr, flush=True)
        sys.exit(1)
