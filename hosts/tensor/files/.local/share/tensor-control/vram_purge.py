"""Synchronous standby-only backend for the existing vram-purge command."""

from contextlib import contextmanager
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import pwd
import signal
import sqlite3
import stat
import subprocess
import sys
import syslog
import time


RUN_DIR = Path('/run/user/1000')
NVIDIA = '/usr/bin/nvidia-smi'
PROTECTED = {
    'systemd', 'dbus-daemon', 'dbus-broker', 'login', 'sshd', 'polkitd',
    'llama-server', 'ollama', 'openrgb', 'OpenLinkHub', 'hypridle', 'hyprlock', 'swayosd-server',
    # Ctrl+L input and window restore require a live compositor.
    'Hyprland', 'Xwayland', 'Xorg',
}
DISPLAY = {'Hyprland', 'Xwayland', 'Xorg'}
MANAGED_UNITS = {'hermes-llama.service', 'ollama.service', 'tensor-gpu-embedding-worker.service',
                 'swaync.service'}


class StandbyEnded(RuntimeError):
    """The authoritative controller no longer confirms the supplied standby."""


class GPUUnavailable(RuntimeError):
    """Manual cleanup cannot take exclusive ownership of the idle GPU."""


class CheckpointUnavailable(OSError):
    """Reclamation is unsafe without a verified pre-signal application inventory."""


def load_checkpoint_module():
    source = Path(__file__).resolve().with_name('gpu-app-checkpoint.py')
    spec = importlib.util.spec_from_file_location('gpu_app_checkpoint_reclaim', source)
    if spec is None or spec.loader is None:
        raise CheckpointUnavailable('Checkpoint module is missing')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def capture_reclamation_checkpoint(run_dir, epoch):
    """Capture once per standby epoch; authorize only matching PID/start identities.

    This inventory is *not* a restoration authorization. The eventual restore
    path must separately confirm which applications were actually terminated.
    The checkpoint's own standby guard prevents a concurrent wake during
    observation. reclaim() also rechecks the epoch before every signal.
    """
    try:
        module = load_checkpoint_module()
        saved = module.capture(run_dir=run_dir, epoch=epoch)
        with module._private_file(saved) as stream:
            data = json.load(stream)
        if (not isinstance(data, dict) or data.get('schema') != module.SCHEMA
                or data.get('purpose') != 'inventory-only'
                or data.get('standby_epoch_ns') != epoch
                or data.get('uid') != os.geteuid()
                or data.get('boot_id') != Path('/proc/sys/kernel/random/boot_id').read_text().strip()
                or not isinstance(data.get('gpu_clients'), list)):
            raise CheckpointUnavailable('Checkpoint identity or format does not match')
        approved = {}
        for row in data['gpu_clients']:
            if not isinstance(row, dict):
                raise CheckpointUnavailable('Invalid checkpoint GPU row')
            pid, start = row.get('pid'), row.get('start_ticks')
            if type(pid) is not int or pid <= 0 or pid in approved:
                raise CheckpointUnavailable('Ambiguous checkpoint GPU process')
            # Missing/unreadable processes are recorded but never signalled.
            if start is not None and (type(start) is not int or start <= 0):
                raise CheckpointUnavailable('Invalid checkpoint process identity')
            approved[pid] = start
        return approved
    except CheckpointUnavailable:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError) as exc:
        raise CheckpointUnavailable('Application checkpoint failed; no GPU clients were signalled') from exc


def _open_controller_file(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        meta = os.fstat(fd)
        if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.geteuid()
                or stat.S_IMODE(meta.st_mode) & 0o077):
            raise StandbyEnded('Invalid visual standby state file')
        return os.fdopen(fd, 'rb')
    except BaseException:
        os.close(fd)
        raise


@contextmanager
def standby_guard(run_dir, epoch=None):
    """Give a concurrent resume priority, then hold its lock for one action."""
    try:
        lock = _open_controller_file(run_dir / 'tensor-visual-standby.lock')
    except OSError as exc:
        raise StandbyEnded('Visual standby lock unavailable') from exc
    with lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            with _open_controller_file(run_dir / 'tensor-visual-standby.json') as marker:
                current_epoch = os.fstat(marker.fileno()).st_mtime_ns
                if marker.read(16) != b'standby\n' or epoch not in (None, current_epoch):
                    raise StandbyEnded('Visual standby ended or changed')
        except OSError as exc:
            raise StandbyEnded('Visual standby state unavailable or transitioning') from exc
        yield current_epoch


def graphics_clients():
    """Read NVIDIA graphics and combined compute/graphics clients."""
    snapshot = subprocess.run([NVIDIA, 'pmon', '-c', '1'], capture_output=True,
                              text=True, check=True, timeout=3).stdout.splitlines()
    if not snapshot or not any(line.startswith('# gpu') for line in snapshot):
        raise ValueError('NVIDIA GPU client report is unavailable')
    clients = set()
    for line in snapshot:
        if not line.strip() or line.startswith('#'):
            continue
        gpu, pid, kind, *_ = line.split()
        if not gpu.isdecimal() or not (pid.isdecimal() or pid == '-'):
            raise ValueError('NVIDIA GPU client report is malformed')
        if pid.isdecimal() and kind in {'G', 'C+G', 'G+C'}:
            clients.add(int(pid))
    return clients


def targets(*, display_only=False, checkpoint, proc_root=Path('/proc')):
    # Reject any PID whose current process was created during or after GPU
    # discovery. A pidfd then keeps both signal passes bound to that process.
    clock_ticks = os.sysconf('SC_CLK_TCK')
    before = int(time.clock_gettime(time.CLOCK_BOOTTIME) * clock_ticks)
    for pid in sorted(graphics_clients() - {0, 1, os.getpid(), os.getppid()}):
        process = proc_root / str(pid)
        try:
            descriptor = os.pidfd_open(pid)
        except ProcessLookupError:
            continue
        eligible = False
        try:
            if process.stat().st_uid != os.geteuid():
                continue
            name = (process / 'comm').read_text().strip()
            cgroup = (process / 'cgroup').read_text().replace('\n', '/').split('/')
            start = int((process / 'stat').read_text().rsplit(')', 1)[1].split()[19])
            eligible = (start < before and name not in PROTECTED and not name.startswith('tmux')
                        and not MANAGED_UNITS.intersection(cgroup)
                        and (name in DISPLAY) == display_only
                        and checkpoint.get(pid) == start)
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        finally:
            if not eligible:
                os.close(descriptor)
        if eligible:
            yield pid, descriptor


def signal_target(descriptor, sig):
    try:
        signal.pidfd_send_signal(descriptor, sig)
        return True
    except ProcessLookupError:
        return False


def open_termination_journal(run_dir, epoch, checkpoint):
    try:
        module = load_checkpoint_module()
        return module.ReclamationJournal(run_dir=run_dir, epoch=epoch,
                                         approved=checkpoint)
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        raise CheckpointUnavailable('Cannot initialize private reclamation evidence') from exc


def reclaim(run_dir, epoch, *, display_only=False):
    """Log the result of the authorized pass without exposing process details."""
    def audit(result):
        try:
            syslog.openlog('tensor-gpu')
            syslog.syslog(syslog.LOG_INFO, f'event=vram-reclaim result={result}')
        except OSError:
            pass

    audit('requested')
    try:
        count = _reclaim(run_dir, epoch, display_only=display_only)
    except StandbyEnded:
        audit('aborted reason=standby-ended')
        raise
    except Exception:
        audit('failed')
        raise
    audit(f'completed targets={count}')
    return count


def _reclaim(run_dir, epoch, *, display_only=False):
    with standby_guard(run_dir, epoch) as current_epoch:
        pass
    checkpoint = capture_reclamation_checkpoint(run_dir, current_epoch)
    # A wake can race capture. Return the existing standby error before trying
    # to create a journal in a no-longer-authorized epoch.
    with standby_guard(run_dir, current_epoch):
        pass
    # Journal creation is a prerequisite to enumeration/signalling, including
    # any later display-only reclamation pass for the same standby epoch.
    journal = open_termination_journal(run_dir, current_epoch, checkpoint)
    signaled = []
    try:
        for pid, descriptor in (targets(display_only=True, checkpoint=checkpoint) if display_only
                                else targets(checkpoint=checkpoint)):
            signaled.append((pid, descriptor))
            with standby_guard(run_dir, current_epoch):
                index = journal.intent(pid, checkpoint[pid], 'SIGTERM')
                delivered = signal_target(descriptor, signal.SIGTERM)
                journal.delivery(pid, index, delivered is True)
        if signaled:
            time.sleep(3)
            with standby_guard(run_dir, current_epoch):
                pass
            remaining = graphics_clients()
            for pid, descriptor in signaled:
                # A process that has ceased to exist no longer requires SIGKILL.
                # Confirm exit only for an identity with a delivered signal.
                exited = journal.observe_exit(pid)
                if pid in remaining and not exited:
                    with standby_guard(run_dir, current_epoch):
                        index = journal.intent(pid, checkpoint[pid], 'SIGKILL')
                        delivered = signal_target(descriptor, signal.SIGKILL)
                        journal.delivery(pid, index, delivered is True)
                    journal.observe_exit(pid)
        return len(signaled)
    except RuntimeError as exc:
        if isinstance(exc, StandbyEnded):
            raise
        raise CheckpointUnavailable('Reclamation evidence failed; stopping further signals') from exc
    finally:
        for _, descriptor in signaled:
            os.close(descriptor)


def load_scheduler_module(name):
    source = Path(__file__).resolve().parent.parent / 'tensor-gpu' / f'{name}.py'
    spec = importlib.util.spec_from_file_location(name, source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def operator_reclaim(run_dir, *, state_dir=None, epoch=None):
    """Apply the same worker-lock and lease-lock ordering as the live FIFO."""
    with standby_guard(run_dir, epoch) as epoch:
        pass
    if state_dir is None:
        state_dir = Path(pwd.getpwuid(os.geteuid()).pw_dir) / '.local/state'
    lease_db = state_dir / 'tensor-gpu-lease/queue.sqlite3'
    if not lease_db.is_file():
        raise GPUUnavailable('Existing GPU lease state is unavailable')
    queue = load_scheduler_module('tensor-gpu-queue')
    lease = load_scheduler_module('tensor-gpu-lease')
    try:
        with queue.worker_lock(state_dir / 'tensor-gpu-queue'):
            with lease.LeaseManager(lease_db, None) as manager, manager._guard():
                if manager._holders():
                    raise GPUUnavailable('A managed GPU owner is present')
                return reclaim(run_dir, epoch)
    except (queue.QueueError, lease.LeaseError, sqlite3.Error) as exc:
        raise GPUUnavailable('FIFO or GPU lease is unavailable') from exc


def main(args):
    manual = args == ['--manual']
    if not manual and (len(args) != 1 or not args[0].isascii()
                       or not args[0].isdecimal() or len(args[0]) > 20):
        print('Usage: vram-purge --standby EPOCH', file=sys.stderr)
        return 2
    if os.geteuid() != 1000:
        print('VRAM reclamation requires the Tensor desktop UID', file=sys.stderr)
        return 1
    try:
        # CLI calls always take the worker and lease locks. The worker uses
        # reclaim() in-process while already holding them.
        count = operator_reclaim(RUN_DIR, epoch=None if manual else int(args[0]))
    except StandbyEnded as exc:
        print(f'VRAM reclamation stopped: {exc}', file=sys.stderr)
        return 3
    except GPUUnavailable as exc:
        print(f'VRAM reclamation deferred: {exc}', file=sys.stderr)
        return 1
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f'VRAM reclamation failed: {type(exc).__name__}', file=sys.stderr)
        return 1
    print(f'VRAM reclamation checked {count} eligible desktop GPU clients')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
