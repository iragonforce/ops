#!/usr/bin/env python3
"""Stage per-PDF work and run the installed MinerU parser in one process.

See tensor-mineru-adapter(1). The FIFO worker supplies the queue lock and
GPU lease. The native parser child uses the existing MinerU environment.
"""
from __future__ import annotations

import argparse
from contextlib import AbstractContextManager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from typing import Callable

_spec = importlib.util.spec_from_file_location("tensor_gpu_queue", Path(__file__).with_name("tensor-gpu-queue.py"))
assert _spec and _spec.loader
_queue = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_queue)
Queue = _queue.Queue
QueueError = _queue.QueueError
MAX_PDF_BYTES = 128 * 1024 * 1024
MINERU_PYTHON = Path.home() / '.local/opt/mineru/.venv/bin/python'
OUTPUT_ROOT = Path.home() / '.local/share/mineru/output'
REVISION = 'mineru-4.2.3-native-standard-v1'
ARTIFACTS = ('middle_json.json', 'markdown.md', 'structured_content.json')


def parse_native(staged: Path, job_id: str, output_root: Path) -> Path:
    """Start one local parser process with no router, listener or remote POST."""
    marker = staged.parent / 'native-result.json'
    if marker.exists() or marker.is_symlink():
        raise QueueError('Existing native result requires reconciliation')
    subprocess.run([str(MINERU_PYTHON), '-B', __file__, str(staged), job_id, str(output_root)],
                   check=True, timeout=900, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    value = json.loads(marker.read_text())
    if value.get('native_id') != job_id:
        raise QueueError('Native result identity mismatch')
    return Path(value['root'])



def _atomic(path: Path, data: bytes) -> None:
    fd, name = tempfile.mkstemp(prefix=".staging-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, path)
        dirfd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        if os.path.exists(name):
            os.unlink(name)


class PDFAdapter:
    """Protected payloads and output checkpoints; not a GPU admission policy."""

    def __init__(self, queue: Queue, payload_root: Path, output_root: Path):
        self.queue = queue
        self.root = payload_root
        self.output_root = output_root.resolve()
        if payload_root.is_symlink():
            raise QueueError("Symlink payload root")
        payload_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = payload_root.stat()
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise QueueError("Payload root must be private")

    def _manifest(self, token: str) -> Path:
        _queue._token(token, "payload_ref")
        return self.root / token / "progress.json"

    def _read(self, token: str) -> dict:
        path = self._manifest(token)
        if path.is_symlink() or path.stat().st_mode & 0o077:
            raise QueueError("Insecure progress manifest")
        return json.loads(path.read_text())

    def _write(self, token: str, value: dict) -> None:
        _atomic(self._manifest(token), json.dumps(value, sort_keys=True).encode())

    def submit_files(self, paths: list[Path], revision: str) -> list[tuple[str, bool]]:
        """One durable queue record per PDF, with immutable private input copies."""
        _queue._token(revision, "operation_revision")
        result = []
        for path in paths:
            if path.suffix.lower() != ".pdf" or path.is_symlink():
                raise QueueError("Only regular, non-symlink PDFs can be staged")
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            try:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_PDF_BYTES:
                    raise QueueError("PDF source is not regular")
                # Capture bytes before acknowledging submission. A changed input
                # cannot change the queued job after this point.
                with os.fdopen(fd, "rb", closefd=False) as source:
                    content = source.read(MAX_PDF_BYTES + 1)
                if len(content) != info.st_size:
                    raise QueueError("PDF input changed or exceeds size limit")
            finally:
                os.close(fd)
            if not content.startswith(b'%PDF-'):
                raise QueueError('Input lacks a PDF header')
            digest = hashlib.sha256(content).hexdigest()
            token = _queue.typed_idempotency_key("mineru_pdf", revision, digest)
            folder = self.root / token
            folder.mkdir(mode=0o700, exist_ok=True)
            if folder.is_symlink() or folder.stat().st_mode & 0o077:
                raise QueueError("Insecure PDF payload directory")
            staged = folder / "input.pdf"
            if not staged.exists():
                _atomic(staged, content)
            if staged.is_symlink() or hashlib.sha256(staged.read_bytes()).hexdigest() != digest:
                raise QueueError("Staged PDF digest mismatch")
            manifest = self._manifest(token)
            if not manifest.exists():
                self._write(token, {"phase": "staged", "digest": digest, "revision": revision})
            record = self._read(token)
            if record["digest"] != digest or record["revision"] != revision:
                raise QueueError("PDF payload identity changed")
            result.append(self.queue.submit_typed("mineru_pdf", revision, digest, token))
        return result

    def _artifacts(self, root: Path) -> tuple[str, dict[str, str]]:
        resolved = root.resolve(strict=True)
        if root.is_symlink() or resolved.parent != self.output_root / "gradio":
            raise QueueError("Result must be a MinerU WebUI run directory")
        hashes = {}
        for name in ARTIFACTS:
            item = resolved / name
            if item.is_symlink() or not item.is_file() or item.stat().st_size == 0:
                raise QueueError("Incomplete MinerU output")
            with item.open("rb") as stream:
                hashes[name] = hashlib.file_digest(stream, "sha256").hexdigest()
                os.fsync(stream.fileno())
        for directory in (resolved, resolved.parent):
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        return resolved.name, hashes

    def run_one(self, *, admit: Callable[[], AbstractContextManager],
                activity: Callable[[], str], convert: Callable[[Path, str], Path],
                worker: str = "mineru-adapter") -> str | None:
        """Claim the FIFO head with worker.lock already held by the caller."""
        job = None
        try:
            with admit():
                job = self.queue.claim(activity(), worker, kinds=("mineru_pdf",),
                                       fifo=True, lease_seconds=1200)
                if job is None:
                    return None
                token = job["payload_ref"]
                progress = self._read(token)
                staged = self.root / token / "input.pdf"
                if (progress["phase"] != "staged" or staged.is_symlink()
                        or hashlib.sha256(staged.read_bytes()).hexdigest() != job["input_digest"]):
                    raise QueueError("PDF is not safe to dispatch")
                self._write(token, {**progress, "phase": "dispatch_unknown", "native_id": job["id"]})
                result_ref, hashes = self._artifacts(convert(staged, job["id"]))
                self._write(token, {**progress, "phase": "result_persisted", "native_id": job["id"],
                                    "result_ref": result_ref, "artifact_sha256": hashes})
            self.queue.finish(job["id"], worker, attempt=job["attempt"],
                              lease_token=job["lease_token"], result_ref=result_ref)
            return job["id"]
        except Exception:
            if job is not None:
                self.queue.finish(job["id"], worker, attempt=job["attempt"],
                                  lease_token=job["lease_token"], error="pdf_outcome_unknown")
            raise

    def result(self, job_id: str) -> dict:
        row = self.queue.db.execute(
            "SELECT state,payload_ref,result_ref FROM jobs WHERE id=? AND kind='mineru_pdf'",
            (job_id,)).fetchone()
        if row is None:
            raise QueueError("Unknown PDF job")
        result = {"job_id": job_id, "state": row["state"]}
        if row["state"] == "completed":
            progress = self._read(row["payload_ref"])
            root = self.output_root / "gradio" / row["result_ref"]
            if (progress.get("native_id") != job_id or
                    self._artifacts(root) != (row["result_ref"], progress.get("artifact_sha256"))):
                raise QueueError("MinerU result integrity mismatch")
            result.update(native_id=job_id, artifact_root=str(root),
                          artifact_sha256=progress["artifact_sha256"])
        return result

    def saved_result(self, job_id: str, token: str) -> str | None:
        try:
            progress = self._read(token)
            if progress['native_id'] != job_id:
                return None
            if progress['phase'] == 'dispatch_unknown':
                native = json.loads((self.root / token / 'native-result.json').read_text())
                if native['native_id'] != job_id:
                    return None
                ref, hashes = self._artifacts(Path(native['root']))
                self._write(token, {**progress, 'phase': 'result_persisted',
                                    'result_ref': ref, 'artifact_sha256': hashes})
                return ref
            ref = progress['result_ref']
            if (progress['phase'] == 'result_persisted'
                    and self._artifacts(self.output_root / 'gradio' / ref) == (ref, progress['artifact_sha256'])):
                return ref
        except (OSError, ValueError, KeyError, QueueError):
            return None
        return None

    def reconcile(self, job_id: str) -> str:
        """Complete a failed record only from an already-durable result marker."""
        row = self.queue.db.execute("SELECT kind,state,payload_ref FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None or row["kind"] != "mineru_pdf" or row["state"] != "failed":
            raise QueueError("Only failed PDF records can be reconciled")
        token = row["payload_ref"]
        progress = self._read(token)
        if progress["phase"] != "result_persisted":
            raise QueueError("Unknown native POST/output outcome; investigate manually, never replay")
        result_ref = progress["result_ref"]
        if self._artifacts(self.output_root / "gradio" / result_ref) != (result_ref, progress.get("artifact_sha256")):
            raise QueueError("Result identity mismatch")
        self.queue.reconcile_pdf_result(job_id, token, result_ref)
        return result_ref


def native_child():
    """Run the documented local parse API and the native WebUI artifact writer."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('staged', type=Path)
    parser.add_argument('job_id')
    parser.add_argument('output_root', type=Path)
    args = parser.parse_args()
    path = Path(__file__).with_name('tensor-gpu-lifecycle-guard.py')
    spec = importlib.util.spec_from_file_location('tensor_pdf_owner_guard', path)
    guard = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = guard
    spec.loader.exec_module(guard)
    if not guard.owner_verified(guard.DEFAULT_DB, 'mineru-standard', os.getppid()):
        raise SystemExit('The MinerU GPU parser requires its FIFO worker lease')
    os.umask(0o077)
    from mineru.parser import parse
    from mineru.kit.gradio.artifacts import persist_parse_result
    from mineru.model.runtime.ownership import RuntimeOwner, release_runtime_owner, runtime_owner

    owner = RuntimeOwner()
    scope = runtime_owner.set(owner)
    try:
        result = parse(args.staged, tier='standard', ocr_mode='auto', image_analysis=True, page_range='')
        native = persist_parse_result(result, args.staged, output_root=args.output_root, page_range='')
    finally:
        runtime_owner.reset(scope)
        release_runtime_owner(owner)
    _atomic(args.staged.parent / 'native-result.json', json.dumps({
        'native_id': args.job_id, 'root': str(native.root),
    }).encode())


if __name__ == "__main__":
    native_child()
