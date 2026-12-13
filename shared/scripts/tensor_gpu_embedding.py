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
import socket
import struct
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
    fd, temporary = tempfile.mkstemp(prefix='.gpu-handoff-', dir=directory)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.link(temporary, path, follow_symlinks=False)
        dirfd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        os.unlink(temporary)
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
def tts_admission(manager, lease, *, owner, manual=False):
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
        with manager.job(owner, 'voxcpm2', _identity(lease), manual=manual):
            yield fd
    finally:
        os.close(fd)


def tts_command(args):
    return [str(TTS / '.venv/bin/python'), str(TTS / 'tts.py'), *args]


def foreground_tts(db, args):
    """User-invoked TTS may use available VRAM in USER without purging desktop apps."""
    lease, desktop = scheduler_modules()
    try:
        with Queue(db) as queue, queue_module.worker_lock(db.parent):
            if queue.paused():
                raise HandoffError('GPU queue is paused for maintenance')
            with scheduler(db, lease, desktop) as manager:
                # Keep FIFO ordering during standby; USER can run ahead of
                # pending work that cannot be admitted until IDLE.
                if manager.scheduler_state() == 'IDLE' and queue.fifo_head() is not None:
                    raise HandoffError('Use tts --queue while idle work is pending')
                with tts_admission(manager, lease, owner='tts-foreground', manual=True) as lock:
                    return subprocess.run(tts_command(args), pass_fds=(lock,)).returncode
    except lease.LeaseError as exc:
        raise HandoffError('GPU is busy or unavailable without VRAM reclamation') from exc


def run_queued_tts(db, queue, lease, manager):
    """Synthesize one claimed FIFO head and publish only after GPU cleanup."""
    worker = 'tts-background'
    claim = None
    with tempfile.TemporaryDirectory(prefix='tts-attempt-', dir=db.parent) as directory:
        try:
            with tts_admission(manager, lease, owner=worker) as lock:
                claim = queue.claim('idle', worker,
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
        ref = 'result-' + row['id']
        try:
            vectors = embed(inputs['inputs'], MODEL)
            validate_vectors(vectors, len(inputs['inputs']))
            data = json.dumps({'revision': REVISION, 'digest': row['input_digest'], 'vectors': vectors},
                              allow_nan=False, separators=(',', ':')).encode()
            private_file(db.parent, ref, data)
            queue.finish(row['id'], row['lease_owner'], attempt=claim['attempt'],
                         lease_token=claim['lease_token'], result_ref=ref)
        except Exception:
            if (db.parent / ref).exists():
                raise HandoffError('Embedding result saved for restart recovery') from None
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
        check = subprocess.run([str(STANDBY_COMMAND), 'standby-epoch'], capture_output=True,
                               text=True, timeout=5, check=True)
        return check.stdout.strip().isascii() and check.stdout.strip().isdecimal()
    except (OSError, subprocess.SubprocessError):
        return False


def scheduler_modules():
    return (_module('tensor_gpu_scheduler_lease', 'tensor-gpu-lease.py'),
            _module('tensor_gpu_scheduler_desktop', 'tensor-gpu-systemd-adapter.py'))


def scheduler(db, lease, desktop):
    path = db.parent.parent / 'tensor-gpu-lease/queue.sqlite3'
    return lease.SchedulerLease(path, desktop.TensorSchedulerBackend(lease.LeaseError))


def embedding_service_available():
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open('http://127.0.0.1:11434/api/tags', timeout=3) as response:
            models = json.loads(response.read(1024 * 1024))['models']
        return any(isinstance(model, dict) and model.get('name') == MODEL for model in models)
    except (OSError, ValueError, KeyError, TypeError):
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


def _start_worker(db):
    if subprocess.run(['/usr/bin/systemctl', '--user', 'is-active', '--quiet',
                       WORKER_UNIT + '.service'], timeout=5).returncode == 0:
        return
    started = subprocess.run(['/usr/bin/systemd-run', '--user', '--collect', '--unit', WORKER_UNIT,
                              '--property=Restart=on-failure', '--property=RestartSec=2s',
                              '/usr/bin/python3', str(Path(__file__).resolve()), '--db', str(db), 'worker'],
                             capture_output=True, timeout=10)
    if started.returncode and subprocess.run(['/usr/bin/systemctl', '--user', 'is-active',
                                               '--quiet', WORKER_UNIT + '.service'], timeout=5).returncode:
        raise HandoffError('Embedding worker could not be started; queued job retained')


def foreground_mineru(db, source):
    """Explicit user PDF conversion; no queue claim, standby purge or desktop stop."""
    pdf = _module('tensor_gpu_mineru', 'tensor-mineru-adapter.py')
    path = Path(source).expanduser()
    if path.suffix.lower() != '.pdf' or path.is_symlink():
        raise HandoffError('Only a regular PDF may be converted')
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as input_file:
            info = os.fstat(input_file.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= pdf.MAX_PDF_BYTES:
                raise HandoffError('PDF size or type is invalid')
            body = input_file.read(pdf.MAX_PDF_BYTES + 1)
        if len(body) != info.st_size or not body.startswith(b'%PDF-'):
            raise HandoffError('PDF changed or has invalid content')
    except (OSError, ValueError) as exc:
        raise HandoffError('Cannot open PDF safely') from exc

    lease, desktop = scheduler_modules()
    try:
        with Queue(db) as queue, queue_module.worker_lock(db.parent):
            if queue.paused():
                raise HandoffError('GPU queue is paused for maintenance')
            with scheduler(db, lease, desktop) as manager:
                if manager.scheduler_state() == 'IDLE' and queue.fifo_head() is not None:
                    raise HandoffError('GPU FIFO has pending work; submit through the queue')
                with manager.job('mineru-foreground', 'mineru-standard',
                                 _identity(lease), manual=True):
                    with tempfile.TemporaryDirectory(prefix='mineru-foreground-',
                                                     dir=db.parent) as directory:
                        staged = Path(directory) / 'input.pdf'
                        pdf._atomic(staged, body)
                        job_id = 'manual-' + uuid.uuid4().hex
                        result_root = pdf.parse_native(staged, job_id, pdf.OUTPUT_ROOT)
                        _, adapter = mineru_adapter(db, queue)
                        ref, digests = adapter._artifacts(result_root)
                print(json.dumps({'artifact_root': str(result_root),
                                  'artifact_sha256': digests, 'result_ref': ref},
                                 sort_keys=True))
                return 0
    except lease.LeaseError as exc:
        raise HandoffError('GPU is busy or unavailable without VRAM reclamation') from exc


def mineru_adapter(db, queue):
    pdf = _module('tensor_gpu_mineru', 'tensor-mineru-adapter.py')
    return pdf, pdf.PDFAdapter(queue, db.parent / 'mineru', pdf.OUTPUT_ROOT)


def run_queued_mineru(db, queue, lease, manager):
    pdf, adapter = mineru_adapter(db, queue)
    try:
        return adapter.run_one(admit=lambda: manager.job('mineru-background', 'mineru-standard',
                                                        _identity(lease)),
                               activity=lambda: 'idle',
                               convert=lambda path, job: pdf.parse_native(path, job, pdf.OUTPUT_ROOT))
    except (pdf.QueueError, QueueError, OSError, ValueError, subprocess.SubprocessError):
        print('MinerU attempt failed; durable conversion state retained', file=sys.stderr, flush=True)
        return None


def saved_job_result(db, queue, row):
    """Verify the protected output left by a worker that exited before finishing its claim."""
    job = row['id']
    try:
        if row['kind'] == 'embedding_batch':
            ref = 'result-' + job
            value = json.loads(read_private(db.parent, ref))
            if value['revision'] != REVISION or value['digest'] != row['input_digest']:
                return None
            validate_vectors(value['vectors'])
        elif row['kind'] == 'qwen_chat':
            ref = 'chat-result-' + job
            value = json.loads(read_private(db.parent, ref))
            if value['model'] != 'qwen3.8-27b-iq3' or value['choices'][0]['finish_reason'] not in ('stop', 'tool_calls'):
                return None
        elif row['kind'] == 'tts_wav':
            ref = 'tts-result-' + job + '.wav'
            verify_wav(db.parent / ref)
        elif row['kind'] == 'mineru_pdf':
            _, adapter = mineru_adapter(db, queue)
            ref = adapter.saved_result(job, row['payload_ref'])
        else:
            return None
        return ref
    except (OSError, ValueError, TypeError, IndexError, KeyError, HandoffError):
        return None


def worker(db):
    """Drain the existing FIFO through the exclusive scheduler lease."""
    lease, desktop = scheduler_modules()
    with Queue(db) as queue, scheduler(db, lease, desktop) as manager:
        while True:
            with queue_module.worker_lock(db.parent, wait=True):
                if manager.recover_interrupted():
                    # No live lease can have a running FIFO claim while we
                    # own worker.lock. Recover immediately after a restart.
                    queue.recover_stale(worker_stopped=True, saved_result=lambda row: saved_job_result(db, queue, row))
                    if manager.scheduler_state() == 'USER':
                        queue.refuse_interactive()
                        return
                    row = queue.fifo_head()
                    if row is not None and not queue.paused() and row['available_at'] <= time.time():
                        try:
                            if row['kind'] == 'qwen_chat':
                                loader = SourceFileLoader('tensor_gpu_chat_broker', str(QWEN_BROKER))
                                spec = importlib.util.spec_from_loader(loader.name, loader)
                                broker = importlib.util.module_from_spec(spec)
                                loader.exec_module(broker)
                                if broker.run_queued_chat(db, queue, manager, _identity(lease), private_file, read_private):
                                    continue
                            elif row['kind'] == 'tts_wav':
                                if run_queued_tts(db, queue, lease, manager):
                                    continue
                            elif row['kind'] == 'mineru_pdf':
                                if run_queued_mineru(db, queue, lease, manager):
                                    continue
                            elif embedding_service_available():
                                with manager.job('embedding-worker', 'ollama:' + MODEL, _identity(lease)):
                                    claim = queue.claim('idle', 'embedding-worker',
                                                        kinds=('embedding_batch',), fifo=True,
                                                        expected_job_id=row['id'])
                                    if claim is not None:
                                        try:
                                            run_admitted(db, claim, _embed_local)
                                        except HandoffError:
                                            pass
                                continue
                        except lease.LeaseError as exc:
                            print(f'GPU admission deferred: {exc}', file=sys.stderr, flush=True)
                elif not _idle():
                    queue.refuse_interactive()
                    return
            time.sleep(2)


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
    submission = invoke('submit-interactive', encoded)
    if submission.get('state') == 'user':
        raise HandoffError('Tensor is in USER')
    job_id = submission.get('job_id')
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


def nexus_exchange(path, request, body=b''):
    """Use the coordinator's existing peer-checked local handoff socket."""
    frame = json.dumps(request, ensure_ascii=False, separators=(',', ':')).encode() + b'\n'
    if len(frame) > 128 * 1024:
        raise HandoffError('Nexus submission header too large')
    # A privileged Nexus operator reads the selected input under their normal
    # permissions, then connects as the coordinator UID. The peer check is
    # identical to the normal Hermes integration.
    if os.geteuid() == 0:
        os.setgid(10000)
        os.setgroups([])
        os.setuid(10000)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(25)
        connection.connect(str(path))
        _, uid, _ = struct.unpack('3i', connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid != 28081:
            raise HandoffError('Unexpected Nexus worker identity')
        connection.sendall(frame)
        if body:
            connection.sendall(body)
        connection.shutdown(socket.SHUT_WR)
        with connection.makefile('rb') as stream:
            raw = stream.readline(MAX_RESULT_BYTES + 1)
    if len(raw) > MAX_RESULT_BYTES or not raw.endswith(b'\n'):
        raise HandoffError('Invalid Nexus GPU receipt')
    return json.loads(raw)


def nexus_submit(kind, source, request_id, socket_path):
    limit = {'qwen_chat': 8192, 'embedding_batch': MAX_WIRE_BYTES,
             'tts_wav': TTS_MAX_INPUT, 'mineru_pdf': 128 * 1024 * 1024}[kind]
    if source == '-':
        content = sys.stdin.buffer.read(limit + 1)
    else:
        with Path(source).open('rb') as stream:
            content = stream.read(limit + 1)
    if not content or len(content) > limit:
        raise HandoffError('Empty or oversized Nexus GPU input')
    if request_id is None:
        fingerprint = hashlib.sha256(kind.encode() + b'\0')
        fingerprint.update(content)
        request_id = str(uuid.UUID(bytes=fingerprint.digest()[:16], version=4))
    body = b''
    if kind == 'qwen_chat':
        request = {'op': 'submit', 'request_id': request_id, 'prompt': content.decode('utf-8')}
    else:
        request = {'op': 'gpu-submit', 'request_id': request_id, 'kind': kind}
        if kind == 'mineru_pdf':
            request['body_bytes'] = len(content)
            body = content
        elif kind == 'tts_wav':
            request['text'] = content.decode('utf-8')
        else:
            request['inputs'] = json.loads(content)
    return nexus_exchange(socket_path, request, body)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--db', type=Path, default=DB)
    sub = ap.add_subparsers(dest='action', required=True)
    sub.add_parser('submit')
    sub.add_parser('submit-interactive', help='Queue one expiring interactive embedding without writer retries')
    sub.add_parser('result')
    sub.add_parser('worker')
    sub.add_parser('gpu-state', help='Print USER, IDLE or ACTIVE')
    sub.add_parser('wake', help='Start the existing worker if the queue has eligible work')
    submit_narration = sub.add_parser('tts-submit', help='Queue a protected UTF-8 narration file')
    submit_narration.add_argument('path', type=Path)
    get_narration = sub.add_parser('tts-result', help='Inspect narration state and verified WAV path')
    get_narration.add_argument('job_id')
    foreground_narration = sub.add_parser('tts-foreground', help='Run foreground VoxCPM2 with GPU ownership')
    foreground_narration.add_argument('args', nargs=argparse.REMAINDER)
    foreground_pdf = sub.add_parser('mineru-foreground', help='Manually convert PDF without VRAM purge')
    foreground_pdf.add_argument('path', type=Path)
    submit_pdf = sub.add_parser('mineru-submit', help='Queue a GPU PDF conversion')
    submit_pdf.add_argument('path', type=Path)
    get_pdf = sub.add_parser('mineru-result', help='Inspect PDF state and verify native artifacts')
    get_pdf.add_argument('job_id')
    ns = sub.add_parser('nexus-submit', help='Persist a managed GPU job on Nexus using a local broker socket')
    ns.add_argument('kind', choices=('qwen_chat', 'embedding_batch', 'tts_wav', 'mineru_pdf'))
    ns.add_argument('input', help='input file or - for stdin; embeddings use a JSON array')
    ns.add_argument('--request-id', help='optional stable UUID to identify this operation')
    nr = sub.add_parser('nexus-result', help='Retrieve a durable Nexus receipt or result')
    nr.add_argument('job_id')
    for client in (ns, nr):
        client.add_argument('--socket', type=Path,
                            default=Path('/srv/containers/data/hermes/data/runtime/tensor-handoff/worker.sock'))
    args = ap.parse_args()
    try:
        if args.action in ('nexus-submit', 'nexus-result'):
            if args.action == 'nexus-submit':
                value = nexus_submit(args.kind, args.input, args.request_id, args.socket)
            else:
                value = nexus_exchange(args.socket, {'op': 'result', 'job_id': args.job_id})
            print(json.dumps(value))
            return int('error' in value)
        if args.action in ('submit', 'submit-interactive'):
            raw = sys.stdin.buffer.read(MAX_WIRE_BYTES + 1)
            if len(raw) > MAX_WIRE_BYTES:
                raise HandoffError('Oversized embedding input')
            value = json.loads(raw)
            if set(value) != {'model', 'inputs'} or value['model'] != MODEL:
                raise HandoffError('Invalid embedding schema')
            interactive = args.action == 'submit-interactive'
            if interactive and not _idle():
                print('{"state":"user"}')
                return 0
            job_id = submit(args.db, value['inputs'], interactive=interactive)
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
        elif args.action == 'gpu-state':
            lease, desktop = scheduler_modules()
            with scheduler(args.db, lease, desktop) as manager:
                print(manager.scheduler_state())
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
        elif args.action == 'mineru-foreground':
            return foreground_mineru(args.db, args.path)
        elif args.action in ('mineru-submit', 'mineru-result'):
            with Queue(args.db) as queue:
                pdf, adapter = mineru_adapter(args.db, queue)
                try:
                    if args.action == 'mineru-submit':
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
            if not _idle():
                with Queue(args.db) as queue:
                    queue.refuse_interactive()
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
