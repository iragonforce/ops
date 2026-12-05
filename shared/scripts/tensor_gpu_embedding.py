#!/usr/bin/env python3
"""Protected Tensor embedding handoff for existing Nexus writers.

Usage: tensor_gpu_embedding.py --help. Dependencies: Python stdlib and the
existing tensor-gpu-queue.py, tensor-gpu-lease.py and
tensor-gpu-systemd-adapter.py. The worker is one transient systemd job while
pending work exists; no persistent daemon or free-running GPU request.
The submit/result CLI is intended for a pinned SSH command, never a public HTTP
listener. Private payloads and vectors stay outside Git and the queue database.
"""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import importlib.util
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time
import uuid
import wave
from urllib.request import ProxyHandler, Request, build_opener

MODULE = Path(__file__).with_name('tensor-gpu-queue.py')
spec = importlib.util.spec_from_file_location('tensor_gpu_queue', MODULE)
queue_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(queue_module)
Queue = queue_module.Queue
QueueError = queue_module.QueueError
MODEL = 'qwen3-embedding:8b-fp16'
REVISION = 'qdrant-embed-v1-qwen3-8b-fp16-source-heading'
DIMENSIONS = 4096
MAX_INPUTS = 3
MAX_INPUT_CHARS = 8000
MAX_WIRE_BYTES = 48000
MAX_RESULT_BYTES = 1024 * 1024
WORKER_UNIT = 'tensor-gpu-embedding-worker'
QWEN_BROKER = Path('/usr/local/libexec/hermes-tensor-inference')
STANDBY_COMMAND = Path.home() / '.local/bin/hibernate'
RECLAIM_COMMAND = Path.home() / '.local/bin/vram-purge'
RECLAIM_TIMEOUT = 15
DB = Path(os.environ.get('TENSOR_GPU_EMBED_DB', str(queue_module.DEFAULT_DIR / 'queue.sqlite3')))

TTS = Path.home() / '.local/share/voxcpm2'
TTS_REVISION = 'voxcpm2-female-01-wav-v1'
TTS_MAX_INPUT = 1200
TTS_MAX_WAV = 24 * 1024 * 1024


class HandoffError(RuntimeError):
    """Fail closed without disclosing protected batch text or vectors."""


class EmbeddingQueueTimeout(HandoffError):
    """The interactive search stopped waiting before an embedding was available."""


def canonical(inputs):
    if (not isinstance(inputs, list) or not 1 <= len(inputs) <= MAX_INPUTS
            or any(not isinstance(s, str) or not s or len(s) > MAX_INPUT_CHARS for s in inputs)):
        raise HandoffError('Invalid embedding batch')
    return json.dumps({'model': MODEL, 'inputs': inputs}, ensure_ascii=False,
                      sort_keys=True, separators=(',', ':')).encode('utf-8')


def digest(inputs):
    return hashlib.sha256(canonical(inputs)).hexdigest()


def private_file(directory, name, data):
    """Write-once durable file; reject links/foreign ownership and weak modes."""
    path = directory / name
    if len(data) > MAX_RESULT_BYTES or path.is_symlink():
        raise HandoffError('Invalid protected handoff file')
    old = os.umask(0o077)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        dirfd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        os.umask(old)
    return path


def read_private(directory, name):
    if not isinstance(name, str) or not queue_module.TOKEN.fullmatch(name):
        raise HandoffError('Invalid handoff reference')
    path = directory / name
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if (not __import__('stat').S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o077 or info.st_size > MAX_RESULT_BYTES):
            raise HandoffError('Unsafe protected handoff file')
        with os.fdopen(fd, 'rb', closefd=False) as src:
            return src.read(MAX_RESULT_BYTES + 1)
    finally:
        os.close(fd)


def submit(db, inputs, *, interactive=False):
    encoded = canonical(inputs)
    if len(encoded) > MAX_WIRE_BYTES:
        raise HandoffError('Oversized embedding batch')
    with Queue(db) as queue:
        ref = 'payload-' + uuid.uuid4().hex
        path = private_file(db.parent, ref, encoded)
        try:
            job_id, created = queue.submit_typed('embedding_batch', REVISION, digest(inputs), ref,
                                                 interactive=interactive)
        except BaseException:
            path.unlink()
            raise
        if not created:
            path.unlink()
            row = queue.db.execute('SELECT payload_ref FROM jobs WHERE id=?', (job_id,)).fetchone()
            if row is None or read_private(db.parent, row['payload_ref']) != encoded:
                raise HandoffError('Existing batch payload mismatch')
        return job_id


def result(db, job_id):
    try:
        if str(uuid.UUID(job_id)) != job_id:
            raise ValueError('invalid ID')
    except (ValueError, TypeError):
        raise HandoffError('Invalid job ID') from None
    with Queue(db) as queue:
        queue.expire_interactive(time.time())
        row = queue.db.execute('SELECT kind,state,operation_revision,input_digest,result_ref FROM jobs WHERE id=?',
                               (job_id,)).fetchone()
        if row is None or row['kind'] != 'embedding_batch' or row['operation_revision'] != REVISION:
            raise HandoffError('Unknown embedding job')
        if row['state'] in ('failed', 'cancelled'):
            raise HandoffError('Embedding batch unavailable; reconcile before retry')
        if row['state'] != 'completed':
            raise HandoffError('Embedding batch not completed')
        data = json.loads(read_private(db.parent, row['result_ref']))
        if (set(data) != {'revision', 'digest', 'vectors'} or data['revision'] != REVISION
                or data['digest'] != row['input_digest']):
            raise HandoffError('Result integrity mismatch')
        validate_vectors(data['vectors'])
        return data


def validate_vectors(vectors, expected=None):
    if (not isinstance(vectors, list) or not 1 <= len(vectors) <= MAX_INPUTS
            or (expected is not None and len(vectors) != expected)
            or any(not isinstance(v, list) or len(v) != DIMENSIONS
                   or any(type(x) not in (int, float) or not __import__('math').isfinite(x) for x in v)
                   for v in vectors)):
        raise HandoffError('Invalid embedding vectors')


def submit_tts(db, path):
    """Stage a bounded text file without following links or reading special files."""
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise HandoffError('Expected a regular narration text file')
        data = source.read(TTS_MAX_INPUT + 1)
    if len(data) > TTS_MAX_INPUT or not data.decode('utf-8-sig').strip():
        raise HandoffError('Expected nonempty UTF-8 narration of at most 1200 bytes')
    digest = hashlib.sha256(data).hexdigest()
    with Queue(db) as queue:
        ref = 'tts-input-' + uuid.uuid4().hex
        staged = private_file(db.parent, ref, data)
        try:
            job_id, created = queue.submit_typed('tts_wav', TTS_REVISION, digest, ref)
        except Exception:
            staged.unlink()
            raise
        if not created:
            staged.unlink()
    return job_id


def verify_wav(path):
    """Validate the finished owner-only, mono PCM16 WAV, including frame bytes."""
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as source:
            meta = os.fstat(source.fileno())
            if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.geteuid()
                    or meta.st_mode & 0o077 or not 44 < meta.st_size <= TTS_MAX_WAV):
                raise HandoffError('Invalid protected WAV file')
            with wave.open(source) as wav:
                frames = wav.getnframes()
                rate = wav.getframerate()
                if (wav.getnchannels() != 1 or wav.getsampwidth() != 2
                        or not 8000 <= rate <= 192000 or not 0 < frames <= TTS_MAX_WAV // 2):
                    raise HandoffError('Invalid WAV format')
                audio = wav.readframes(frames)
                if len(audio) != 2 * frames or not any(audio):
                    raise HandoffError('Empty or truncated WAV audio')
                return {'frames': frames, 'sample_rate': rate}
    except (OSError, EOFError, wave.Error) as exc:
        raise HandoffError('Invalid WAV output') from exc


def tts_result(db, job_id):
    if str(uuid.UUID(job_id)) != job_id:
        raise HandoffError('Invalid narration job ID')
    with Queue(db) as queue:
        row = queue.db.execute(
            "SELECT state,result_ref FROM jobs WHERE id=? AND kind='tts_wav'", (job_id,)).fetchone()
    if row is None:
        raise HandoffError('Unknown narration job')
    result = {'job_id': job_id, 'state': row['state']}
    if row['state'] == 'completed':
        ref = 'tts-result-' + job_id + '.wav'
        if row['result_ref'] != ref:
            raise HandoffError('Invalid narration result reference')
        path = db.parent / ref
        result.update(path=str(path), **verify_wav(path))
    return result


@contextmanager
def tts_admission(db, lease, desktop, *, foreground):
    """Call with worker.lock held. Retain the historical engine lock inside it."""
    lock = TTS / '.inference.lock'
    fd = os.open(lock, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        meta = os.fstat(fd)
        if not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.geteuid() or meta.st_mode & 0o022:
            raise HandoffError('Unsafe VoxCPM2 inference lock')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise lease.LeaseError('VoxCPM2 already in use') from exc
        with lease.LeaseManager(db.parent.parent / 'tensor-gpu-lease/queue.sqlite3',
                                desktop.TensorSleepAwareBackend(), require_identity=True) as manager:
            token = manager.acquire('tts-foreground' if foreground else 'tts-background',
                                    'voxcpm2', activity='active' if foreground else 'idle',
                                    foreground=foreground, identity=_identity(lease))
            try:
                yield fd
            finally:
                if manager.release(token) != 'normal':
                    raise HandoffError('VoxCPM2 cleanup requires GPU owner recovery')
    finally:
        os.close(fd)


def tts_command(args):
    return [str(TTS / '.venv/bin/python'), str(TTS / 'tts.py'), *args]


def foreground_tts(db, args):
    lease = _module('tensor_gpu_tts_lease', 'tensor-gpu-lease.py')
    desktop = _module('tensor_gpu_tts_desktop', 'tensor-gpu-systemd-adapter.py')
    queue_module.ensure_private_state(db)
    try:
        with queue_module.worker_lock(db.parent):
            with tts_admission(db, lease, desktop, foreground=True) as lock:
                return subprocess.run(tts_command(args), pass_fds=(lock,)).returncode
    except lease.LeaseError as exc:
        raise HandoffError('GPU is unavailable for foreground VoxCPM2') from exc


def run_queued_tts(db, queue, lease, desktop):
    """Synthesize one claimed FIFO head and publish only after GPU cleanup."""
    worker = 'tts-background'
    claim = None
    with tempfile.TemporaryDirectory(prefix='tts-attempt-', dir=db.parent) as directory:
        try:
            with tts_admission(db, lease, desktop, foreground=False) as lock:
                claim = queue.claim('idle' if _idle() else 'active', worker,
                                    kinds=('tts_wav',), fifo=True, lease_seconds=600)
                if claim is None:
                    return False
                raw = read_private(db.parent, claim['payload_ref'])
                if (claim['operation_revision'] != TTS_REVISION
                        or hashlib.sha256(raw).hexdigest() != claim['input_digest']):
                    raise HandoffError('Narration input integrity mismatch')
                path = private_file(Path(directory), 'narration.txt', raw)
                ref = 'tts-result-' + claim['id'] + '.wav'
                result = db.parent / ref
                audio = path.with_suffix('.wav')
                if not result.exists():
                    subprocess.run(tts_command([str(path)]), check=True, timeout=480,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   pass_fds=(lock,))
                    verify_wav(audio)
            if audio.exists():
                # Link only after cleanup. The destination must never overwrite.
                os.link(audio, result, follow_symlinks=False)
            verify_wav(result)
            with os.fdopen(os.open(result, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as persisted:
                os.fsync(persisted.fileno())
            dirfd = os.open(db.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(dirfd)
            finally:
                os.close(dirfd)
            queue.finish(claim['id'], worker, attempt=claim['attempt'],
                         lease_token=claim['lease_token'], result_ref=ref)
        except (lease.LeaseError, HandoffError, OSError, subprocess.SubprocessError) as exc:
            if claim is None:
                if isinstance(exc, lease.LeaseError):
                    return False
                raise
            queue.finish(claim['id'], worker, attempt=claim['attempt'],
                         lease_token=claim['lease_token'], error='tts_failed')
    return True


def run_admitted(db, claim, embed):
    """Execute one *externally admitted* claim with a caller-supplied Ollama API.

    No admission is inferred from claim(activity='idle'). The caller must hold
    a verified GPU lease through return; failure never advances a writer cursor.
    """
    with Queue(db) as queue:
        row = queue.db.execute('SELECT * FROM jobs WHERE id=?', (claim['id'],)).fetchone()
        if (row is None or row['kind'] != 'embedding_batch' or row['state'] != 'running'
                or row['lease_token'] != claim['lease_token'] or row['attempts'] != claim['attempt']
                or row['lease_until'] is None or row['lease_until'] <= time.time()
                or row['operation_revision'] != REVISION):
            raise HandoffError('Invalid embedding claim')
        inputs = json.loads(read_private(db.parent, row['payload_ref']))
        if set(inputs) != {'model', 'inputs'} or inputs['model'] != MODEL or digest(inputs['inputs']) != row['input_digest']:
            raise HandoffError('Embedding input integrity mismatch')
        ref = 'result-' + uuid.uuid4().hex
        try:
            vectors = embed(inputs['inputs'], MODEL)
            validate_vectors(vectors, len(inputs['inputs']))
            data = json.dumps({'revision': REVISION, 'digest': row['input_digest'], 'vectors': vectors},
                              allow_nan=False, separators=(',', ':')).encode()
            private_file(db.parent, ref, data)
            queue.finish(row['id'], row['lease_owner'], attempt=claim['attempt'],
                         lease_token=claim['lease_token'], result_ref=ref)
        except Exception:
            (db.parent / ref).unlink(missing_ok=True)
            try:
                queue.finish(row['id'], row['lease_owner'], attempt=claim['attempt'],
                             lease_token=claim['lease_token'], error='embedding_failed')
            except QueueError:
                pass  # Lease expired: recovery controls the next attempt.
            raise HandoffError('Embedding attempt failed; queued retry retained') from None


def _module(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    if spec is None or spec.loader is None:
        raise HandoffError('GPU admission component unavailable')
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _identity(lease):
    pid = os.getpid()
    stat = (Path('/proc') / str(pid) / 'stat').read_text().rsplit(')', 1)[1].split()
    return lease.OwnerIdentity(Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
                               pid, int(stat[19]))


def _idle():
    try:
        check = subprocess.run([str(STANDBY_COMMAND), 'status'], capture_output=True,
                               text=True, timeout=5, check=True)
        return check.stdout.strip() == 'visual standby'
    except (OSError, subprocess.SubprocessError):
        return False


def _standby_epoch():
    """Ask the standby controller for the current transition's identity."""
    try:
        check = subprocess.run([str(STANDBY_COMMAND), 'standby-epoch'], capture_output=True,
                               text=True, timeout=5, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    epoch = check.stdout.strip()
    return epoch if epoch.isascii() and epoch.isdecimal() else None


def _run_reclaim(epoch):
    return subprocess.run([str(RECLAIM_COMMAND), '--standby', epoch], check=False,
                          timeout=RECLAIM_TIMEOUT).returncode


def _reserve_reclaim(queue, row, epoch):
    """Persist the attempt before any signal so a crash cannot repeat it."""
    ticket = f"{epoch}:{row['id']}"
    with queue.transaction():
        current = queue.fifo_head()
        if (current is None or current['id'] != row['id'] or current['state'] not in ('pending', 'retry')
                or current['available_at'] > time.time() or queue.paused()):
            return False
        return queue.db.execute("""
            INSERT INTO settings(key,value) VALUES('standby_reclaim',?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value WHERE value!=excluded.value
        """, (ticket,)).rowcount == 1


def _prepare_fifo_head(queue, row, manager, backend):
    """Check ownership. None means reclaim was already tried and the worker should wait for a new wake."""
    epoch = _standby_epoch()
    if epoch is None or queue.paused():
        return False
    current = queue.fifo_head()
    if current is None or current['id'] != row['id']:
        return False
    # Caller holds worker.lock. Hold the same lease lock used by acquire()
    # until the purge exits, so no GPU owner can appear during cleanup.
    with manager._guard():
        if manager._holders():
            return False
        if manager._state()['mode'] != 'normal' or backend.preflight():
            # Preserve the usual admission and lease-recovery behavior.
            return _standby_epoch() == epoch
        if _standby_epoch() != epoch:
            return False
        if not _reserve_reclaim(queue, row, epoch):
            return None
        try:
            status = _run_reclaim(epoch)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"Standby VRAM reclaim deferred: {type(exc).__name__}", file=sys.stderr, flush=True)
            return False
        if status != 0:
            print(f"Standby VRAM reclaim deferred: purge exit {status}", file=sys.stderr, flush=True)
            return False
        if backend.preflight():
            return _standby_epoch() == epoch
        try:
            reasons = ', '.join(backend.snapshot()['reasons'])
        except (OSError, RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            reasons = 'GPU evidence unavailable'
        print(f"Standby VRAM reclaim deferred: admission still denied ({reasons})",
              file=sys.stderr, flush=True)
        return False


def _embed_local(inputs, model):
    encoded = json.dumps({'model': model, 'input': inputs, 'keep_alive': 0}).encode()
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(Request('http://127.0.0.1:11434/api/embed', data=encoded,
                                 headers={'Content-Type': 'application/json'}), timeout=180) as response:
            data = response.read(MAX_RESULT_BYTES + 1)
        if len(data) > MAX_RESULT_BYTES:
            raise HandoffError('Embedding result exceeded bound')
        return json.loads(data)['embeddings']
    except (OSError, ValueError, KeyError):
        raise HandoffError('Ollama embedding unavailable') from None


def _unload_local_model():
    opener = build_opener(ProxyHandler({}))
    for _ in range(20):
        with opener.open('http://127.0.0.1:11434/api/ps', timeout=5) as response:
            resident = [m.get('name') for m in json.loads(response.read(65537)).get('models', [])]
        if MODEL not in resident:
            return
        time.sleep(1)
    # keep_alive=0 requests Ollama to unload when the request finishes. Never
    # force-stop a model potentially shared with an uncoordinated active client.
    raise HandoffError('Embedding model still resident; GPU lease retained')


def _start_worker(db):
    if subprocess.run(['/usr/bin/systemctl', '--user', 'is-active', '--quiet',
                       WORKER_UNIT + '.service'], timeout=5).returncode == 0:
        return
    started = subprocess.run(['/usr/bin/systemd-run', '--user', '--collect', '--unit', WORKER_UNIT,
                              '/usr/bin/python3', str(Path(__file__).resolve()), '--db', str(db), 'worker'],
                             capture_output=True, timeout=10)
    if started.returncode and subprocess.run(['/usr/bin/systemctl', '--user', 'is-active',
                                               '--quiet', WORKER_UNIT + '.service'], timeout=5).returncode:
        raise HandoffError('Embedding worker could not be started; queued job retained')


def mineru_adapter(db, queue):
    pdf = _module('tensor_gpu_mineru', 'tensor-mineru-adapter.py')
    return pdf, pdf.PDFAdapter(queue, db.parent / 'mineru', pdf.OUTPUT_ROOT)


def run_queued_mineru(db, queue, lease, desktop):
    pdf, adapter = mineru_adapter(db, queue)
    if not pdf.maintenance_active():
        raise HandoffError('Pending MinerU requires the WebUI maintenance gate')

    @contextmanager
    def admit():
        with lease.LeaseManager(db.parent.parent / 'tensor-gpu-lease/queue.sqlite3',
                                desktop.TensorSleepAwareBackend(), require_identity=True) as manager:
            token = manager.acquire('mineru-background', 'mineru-standard', activity='idle',
                                    identity=_identity(lease))
            try:
                yield
            finally:
                if manager.release(token) != 'normal':
                    raise HandoffError('MinerU GPU cleanup requires owner recovery')

    try:
        return adapter.run_one(admit=admit, activity=lambda: 'idle' if _idle() else 'active',
                               convert=lambda path, job: pdf.parse_native(path, job, pdf.OUTPUT_ROOT))
    except lease.LeaseError:
        return None
    except (pdf.QueueError, QueueError, OSError, ValueError, subprocess.SubprocessError):
        raise HandoffError('MinerU attempt fenced; inspect its private result before reconciliation') from None


def worker(db):
    """Drain eligible FIFO jobs only in verified visual standby under the shared GPU lease."""
    lease = _module('tensor_gpu_embedding_lease', 'tensor-gpu-lease.py')
    desktop = _module('tensor_gpu_embedding_desktop', 'tensor-gpu-systemd-adapter.py')
    with Queue(db) as queue:
        while True:
            with queue_module.worker_lock(db.parent, wait=True):
                queue.recover_stale()
                row = queue.fifo_head()
                if row is None or not _idle():
                    return
                ready = row['state'] in ('pending', 'retry') and row['available_at'] <= time.time() and not queue.paused()
                if ready and row['kind'] == 'mineru_pdf':
                    pdf, _ = mineru_adapter(db, queue)
                    ready = pdf.maintenance_active()
                if ready:
                    gpu = desktop.TensorSleepAwareBackend()
                    with lease.LeaseManager(db.parent.parent / 'tensor-gpu-lease/queue.sqlite3',
                                            gpu, require_identity=True) as manager:
                        ready = _prepare_fifo_head(queue, row, manager, gpu)
                    if ready is None:
                        return
                if ready:
                    if row['kind'] == 'qwen_chat':
                        # The extensionless broker owns the bounded chat protocol and model lifecycle.
                        loader = SourceFileLoader('tensor_gpu_chat_broker', str(QWEN_BROKER))
                        spec = importlib.util.spec_from_loader(loader.name, loader)
                        broker = importlib.util.module_from_spec(spec)
                        loader.exec_module(broker)
                        if broker.run_queued_chat(db, queue, _idle, private_file, read_private):
                            continue
                    elif row['kind'] == 'tts_wav':
                        if run_queued_tts(db, queue, lease, desktop):
                            continue
                    elif row['kind'] == 'mineru_pdf':
                        if run_queued_mineru(db, queue, lease, desktop):
                            continue
                    else:
                        with lease.LeaseManager(db.parent.parent / 'tensor-gpu-lease/queue.sqlite3',
                                                desktop.TensorSleepAwareBackend(),
                                                require_identity=True) as manager:
                            try:
                                token = manager.acquire('embedding-worker', 'ollama:' + MODEL,
                                                        activity='idle', identity=_identity(lease))
                            except lease.LeaseError:
                                if manager.status()['mode'] != 'normal':
                                    raise HandoffError('Unresolved GPU lifecycle state; job retained') from None
                            else:
                                try:
                                    # Desktop activity can resume during acquisition.
                                    activity = 'idle' if _idle() else 'active'
                                    claim = queue.claim(activity, 'embedding-worker',
                                                        kinds=('embedding_batch',), fifo=True,
                                                        expected_job_id=row['id'])
                                    if claim is not None:
                                        try:
                                            run_admitted(db, claim, _embed_local)
                                        except HandoffError:
                                            pass  # The fenced queue records retry or terminal failure.
                                        continue
                                finally:
                                    _unload_local_model()
                                    manager.release(token)
            time.sleep(5)


def persist_retry_file(directory, name, data):
    """Publish a complete private receipt atomically without overwriting it."""
    staged = private_file(directory, 'stage-' + uuid.uuid4().hex, data)
    try:
        try:
            os.link(staged, directory / name, follow_symlinks=False)
        except FileExistsError:
            if read_private(directory, name) != data:
                raise HandoffError('Persisted Tensor handoff differs')
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        staged.unlink()


def remote_embed(inputs, command, *, timeout=30, retry_dir=None):
    """Use the existing Tensor queue. Scheduled writers can retain a durable handoff."""
    encoded = canonical(inputs)
    if len(encoded) > MAX_WIRE_BYTES or not command or not isinstance(command, list) or any(
            not isinstance(x, str) or not x for x in command):
        raise HandoffError('Invalid remote embedding command or input')

    def invoke(action, payload):
        delay = 2
        while True:
            try:
                proc = subprocess.run([*command, action], input=payload, capture_output=True,
                                      timeout=min(10, timeout), check=False)
            except subprocess.TimeoutExpired:
                proc = None
            except OSError:
                raise HandoffError('Tensor embedding command unavailable') from None
            if proc is not None and proc.returncode == 0:
                try:
                    if len(proc.stdout) <= MAX_RESULT_BYTES:
                        return json.loads(proc.stdout)
                except ValueError:
                    pass
                raise HandoffError('Invalid Tensor embedding response')
            if retry_dir is None or (proc is not None and proc.returncode not in (75, 255)):
                raise HandoffError('Tensor embedding handoff unavailable')
            time.sleep(delay)
            delay = min(30, delay * 2)

    key = queue_module.typed_idempotency_key('embedding_batch', REVISION, digest(inputs))
    intent = 'input-' + key
    receipt = 'ack-' + key
    job_id = None
    if retry_dir is not None:
        if not retry_dir.is_absolute():
            raise HandoffError('Tensor retry directory must be absolute')
        queue_module.ensure_private_state(retry_dir / 'unused.sqlite3')
        persist_retry_file(retry_dir, intent, encoded)
        try:
            job_id = read_private(retry_dir, receipt).decode('ascii')
        except FileNotFoundError:
            pass
    if job_id is None:
        job_id = invoke('submit', encoded)['job_id']
        if not isinstance(job_id, str) or str(uuid.UUID(job_id)) != job_id:
            raise HandoffError('Invalid handoff ID')
        if retry_dir is not None:
            persist_retry_file(retry_dir, receipt, job_id.encode('ascii'))
    elif str(uuid.UUID(job_id)) != job_id:
        raise HandoffError('Invalid persisted handoff ID')

    end = time.monotonic() + timeout
    while retry_dir is not None or time.monotonic() < end:
        response = invoke('result', job_id.encode())
        if response.get('state') == 'pending':
            time.sleep(5 if retry_dir is not None else min(1, max(0, end - time.monotonic())))
            continue
        if response.get('revision') != REVISION or response.get('digest') != digest(inputs):
            raise HandoffError('Remote result integrity mismatch')
        vectors = response['vectors']
        validate_vectors(vectors, len(inputs))
        if retry_dir is not None:
            (retry_dir / receipt).unlink(missing_ok=True)
            (retry_dir / intent).unlink(missing_ok=True)
        return vectors
    raise HandoffError('Embedding queued; writer must retry without checkpoint advance')


def writer_embed(inputs, direct):
    raw = os.environ.get('QDRANT_MEMORY_EMBED_COMMAND')
    if raw is None:
        return direct(inputs)
    try:
        # Hermes `config set` treats a bare JSON array as a YAML list; the
        # `json:` prefix keeps an MCP env value a string without changing the
        # existing JSON-array service environment contract.
        command = json.loads(raw.removeprefix('json:'))
        timeout = int(os.environ.get('TENSOR_GPU_EMBED_WAIT_SECONDS', '30'))
        if not 1 <= timeout <= 3600:
            raise ValueError('Invalid embedding wait')
        recovery = os.environ.get('QDRANT_MEMORY_EMBED_RECOVERY_DIR')
        return remote_embed(inputs, command, timeout=timeout, retry_dir=Path(recovery) if recovery else None)
    except (ValueError, TypeError, KeyError, HandoffError):
        raise HandoffError('Queued embedding unavailable; writer checkpoint unchanged') from None


def interactive_embed(inputs, *, deadline):
    """Submit once to Tensor and poll within the caller's monotonic deadline."""
    try:
        command = json.loads(os.environ['QDRANT_MEMORY_EMBED_COMMAND'].removeprefix('json:'))
        if not isinstance(command, list) or not command or any(not isinstance(x, str) or not x for x in command):
            raise ValueError('invalid command')
    except (KeyError, TypeError, ValueError):
        raise HandoffError('Interactive embedding route unavailable') from None

    def invoke(action, payload):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise EmbeddingQueueTimeout()
        try:
            proc = subprocess.run([*command, action], input=payload, capture_output=True,
                                  timeout=min(10, remaining), check=True)
            value = json.loads(proc.stdout) if len(proc.stdout) <= MAX_RESULT_BYTES else None
            if not isinstance(value, dict):
                raise ValueError('invalid result')
            return value
        except subprocess.TimeoutExpired:
            if time.monotonic() >= deadline:
                raise EmbeddingQueueTimeout() from None
            raise HandoffError('Tensor embedding transport timed out') from None
        except (OSError, ValueError, subprocess.CalledProcessError):
            raise HandoffError('Tensor embedding transport or job failed') from None

    encoded = canonical(inputs)
    job_id = invoke('submit-interactive', encoded).get('job_id')
    try:
        if str(uuid.UUID(job_id)) != job_id:
            raise ValueError('invalid ID')
    except (AttributeError, TypeError, ValueError):
        raise HandoffError('Invalid Tensor embedding receipt') from None
    while True:
        response = invoke('result', job_id.encode())
        if response.get('state') == 'pending':
            time.sleep(min(1, max(0, deadline - time.monotonic())))
            continue
        if response.get('revision') != REVISION or response.get('digest') != digest(inputs):
            raise HandoffError('Remote result integrity mismatch')
        vectors = response.get('vectors')
        validate_vectors(vectors, len(inputs))
        return vectors


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--db', type=Path, default=DB)
    sub = ap.add_subparsers(dest='action', required=True)
    sub.add_parser('submit')
    sub.add_parser('submit-interactive', help='Queue one expiring interactive embedding without writer retries')
    sub.add_parser('result')
    sub.add_parser('worker')
    sub.add_parser('wake', help='Start the existing worker if the queue has eligible work')
    submit_narration = sub.add_parser('tts-submit', help='Queue a protected UTF-8 narration file')
    submit_narration.add_argument('path', type=Path)
    get_narration = sub.add_parser('tts-result', help='Inspect narration state and verified WAV path')
    get_narration.add_argument('job_id')
    foreground_narration = sub.add_parser('tts-foreground', help='Run foreground VoxCPM2 with GPU ownership')
    foreground_narration.add_argument('args', nargs=argparse.REMAINDER)
    submit_pdf = sub.add_parser('mineru-submit', help='Stage a PDF during guarded WebUI maintenance')
    submit_pdf.add_argument('path', type=Path)
    get_pdf = sub.add_parser('mineru-result', help='Inspect PDF state and verify native artifacts')
    get_pdf.add_argument('job_id')
    args = ap.parse_args()
    try:
        if args.action in ('submit', 'submit-interactive'):
            raw = sys.stdin.buffer.read(MAX_WIRE_BYTES + 1)
            if len(raw) > MAX_WIRE_BYTES:
                raise HandoffError('Oversized embedding input')
            value = json.loads(raw)
            if set(value) != {'model', 'inputs'} or value['model'] != MODEL:
                raise HandoffError('Invalid embedding schema')
            job_id = submit(args.db, value['inputs'], interactive=args.action == 'submit-interactive')
            with Queue(args.db) as queue:
                state = queue.db.execute('SELECT state FROM jobs WHERE id=?', (job_id,)).fetchone()['state']
            if state in ('pending', 'retry', 'running'):
                try:
                    _start_worker(args.db)
                except (HandoffError, OSError, subprocess.SubprocessError):
                    # The job is durable; the caller can repeat submission by digest.
                    return 75
            print(json.dumps({'job_id': job_id}))
        elif args.action == 'worker':
            worker(args.db)
        elif args.action == 'wake':
            with Queue(args.db) as queue:
                pending = not queue.paused() and queue.fifo_head() is not None
            if pending:
                _start_worker(args.db)
        elif args.action == 'tts-submit':
            job_id = submit_tts(args.db, args.path)
            print(json.dumps(tts_result(args.db, job_id)))
            if _idle():
                _start_worker(args.db)
        elif args.action == 'tts-result':
            print(json.dumps(tts_result(args.db, args.job_id)))
        elif args.action == 'tts-foreground':
            return foreground_tts(args.db, args.args[1:] if args.args[:1] == ['--'] else args.args)
        elif args.action in ('mineru-submit', 'mineru-result'):
            with Queue(args.db) as queue:
                pdf, adapter = mineru_adapter(args.db, queue)
                try:
                    if args.action == 'mineru-submit':
                        if not pdf.maintenance_active():
                            raise HandoffError('MinerU WebUI maintenance gate is required')
                        job_id, _ = adapter.submit_files([args.path], pdf.REVISION)[0]
                    else:
                        job_id = args.job_id
                    outcome = adapter.result(job_id)
                except pdf.QueueError as exc:
                    raise HandoffError('MinerU handoff refused') from exc
            print(json.dumps(outcome))
            if args.action == 'mineru-submit' and outcome['state'] == 'pending':
                _start_worker(args.db)
        else:
            job_id = sys.stdin.buffer.read(80).decode().strip()
            try:
                print(json.dumps(result(args.db, job_id)))
            except HandoffError as exc:
                if str(exc) != 'Embedding batch not completed':
                    raise
                print('{"state":"pending"}')
        return 0
    except (HandoffError, QueueError, OSError, ValueError, KeyError):
        print('STOP: Tensor GPU handoff unavailable', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
