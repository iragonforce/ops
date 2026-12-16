#!/usr/bin/env python3
"""Tensor GPU evidence, IDLE reclamation and managed systemd model cleanup.

The CLI prints read-only probe evidence. The live worker uses
TensorSchedulerBackend with the scheduler lease and the visual standby lock.
See tensor-gpu-systemd-adapter(1).
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Callable
from urllib.request import ProxyHandler, Request, build_opener

SCRIPT_DIR = Path(__file__).resolve().parent
PROBE_FILE = SCRIPT_DIR / 'tensor-gpu-probe.py'
WALLPAPER_UNIT = 'wallpaper-engine-sync.service'
SWAYNC_UNIT = 'swaync.service'
SWAYOSD_DESKTOP = 'swayosd-local-wayland'
DESKTOP_COMPUTE_EXES = {
    WALLPAPER_UNIT: frozenset({'/opt/linux-wallpaperengine/linux-wallpaperengine',
                              '/usr/bin/linux-wallpaperengine'}),
    SWAYNC_UNIT: frozenset({'/usr/bin/swaync'}),
}
REQUIRED_FREE_MIB = 10200
RESTORE_DB = Path.home() / '.local/state/tensor-gpu-lease/queue.sqlite3'


class AdapterError(RuntimeError):
    """A safety or state verification failure; do not change lease state to normal."""


def load_probe():
    spec = importlib.util.spec_from_file_location('tensor_gpu_probe_stage2c', PROBE_FILE)
    if not spec or not spec.loader:
        raise AdapterError('Cannot load existing read-only GPU probe')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_restore_mailbox():
    path = SCRIPT_DIR / 'tensor-gpu-restore-mailbox.py'
    spec = importlib.util.spec_from_file_location('tensor_gpu_restore_mailbox_adapter', path)
    if not spec or not spec.loader:
        raise AdapterError('Restoration transport component unavailable')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def systemctl_command(argv: list[str]) -> str:
    """Only the caller-selected, exact systemctl argv; never a shell command."""
    cp = subprocess.run(argv, check=True, capture_output=True, text=True, timeout=30)
    return cp.stdout.strip()


class TensorDesktopBackend:
    """Implements the Stage 2 lease backend protocol; NOT CLI-activated.

    A future caller must hold the LeaseManager lock, establish real owner
    lifecycle/recovery, and guard independent wallpaper restarts first.
    """

    def __init__(self, *, run: Callable[[list[str]], str] = systemctl_command,
                 observe: Callable[[], dict] | None = None,
                 required_free_mib: int = REQUIRED_FREE_MIB):
        if not 1 <= required_free_mib <= 12227:
            raise ValueError('Unreasonable single-GPU free-VRAM threshold')
        self.run = run
        self.required_free_mib = required_free_mib
        if observe is None:
            probe_module = load_probe()
            self.observe = lambda: probe_module.probe(required_free_mib=required_free_mib)
        else:
            self.observe = observe

    def snapshot(self) -> dict:
        report = self.observe()
        if not isinstance(report, dict) or report.get('mode') != 'read-only':
            raise AdapterError('Missing trusted read-only probe result')
        evidence = report.get('evidence')
        if not isinstance(evidence, dict) or not isinstance(report.get('reasons'), list):
            raise AdapterError('Malformed probe result')
        required = {
            'wallpaper_service', 'wallpaper_child_pids', 'hermes_llama_service',
            'cuda_compute_pids', 'gpu_memory', 'ollama_loaded_models',
        }
        if not required.issubset(evidence):
            raise AdapterError('Incomplete GPU evidence')
        return report

    def _wallpaper_state(self) -> tuple[str, list[int]]:
        evidence = self.snapshot()['evidence']
        state = evidence['wallpaper_service']
        children = evidence['wallpaper_child_pids']
        if state not in ('active', 'inactive'):
            raise AdapterError(f'Wallpaper unit state not stable: {state!r}')
        if not isinstance(children, list) or any(not isinstance(p, int) or p <= 0 for p in children):
            raise AdapterError('Cannot verify wallpaper children')
        if state == 'inactive' and children:
            raise AdapterError('Orphan wallpaper GPU processes exist')
        return state, children

    def wallpaper_active(self) -> bool:
        state, _ = self._wallpaper_state()
        return state == 'active'

    def stop_wallpaper(self) -> None:
        state, _ = self._wallpaper_state()
        if state == 'active':
            self.run(['/usr/bin/systemctl', '--user', 'stop', WALLPAPER_UNIT])
        after, children = self._wallpaper_state()
        if after != 'inactive' or children:
            raise AdapterError('Wallpaper supervisor/children did not stop')

    def start_wallpaper(self, *, restoration_grant: str | None = None) -> None:
        """Start only the guarded unit; no grant appears in systemctl argv.

        The two-phase lease manager must hold gpu-restore.lock while calling
        this method. The service consumes the private mailbox delivery, and
        the arbiter independently verifies the durable SQLite capability.
        """
        state, _ = self._wallpaper_state()
        if restoration_grant is not None and state != 'inactive':
            raise AdapterError('Refusing grant when wallpaper is already active')
        if state == 'inactive':
            transport = load_restore_mailbox() if restoration_grant is not None else None
            if transport is not None:
                transport.publish(RESTORE_DB, restoration_grant)
            try:
                self.run(['/usr/bin/systemctl', '--user', 'start', WALLPAPER_UNIT])
            finally:
                # Remove an unconsumed capability even after a failed start.
                # A successful service startup has already consumed it.
                if transport is not None:
                    transport.revoke(RESTORE_DB, restoration_grant)
        after, _ = self._wallpaper_state()
        if after != 'active':
            raise AdapterError('Wallpaper supervisor did not start')

    def safe_to_acquire(self) -> bool:
        # Called by the lease state machine AFTER a verified scoped wallpaper stop.
        # A positive candidate remains insufficient until request admission,
        # idle authorization, and uncoordinated-client containment are installed.
        report = self.snapshot()
        return report.get('admission_candidate') is True and not report['reasons']

    def inference_memory_released(self) -> bool:
        # Never infer memory release from HTTP /health or process termination alone.
        # Candidate requires all NVIDIA/process/model evidence to pass.
        report = self.snapshot()
        return report.get('admission_candidate') is True and not report['reasons']



class TensorSchedulerBackend:
    """Tensor's live IDLE reclamation and managed service cleanup."""

    RUN_DIR = Path('/run/user/1000')
    CONTROL = Path.home() / '.local/share/tensor-control'
    LLAMA_UNIT = 'hermes-llama.service'
    LLAMA_RESOURCE = 'qwen3.8-27b-iq3'
    LLAMA_MODEL = Path.home() / '.local/share/llama.cpp/models/Qwen3.8-27B-UD-IQ3_XXS.gguf'

    def __init__(self, lease_error, *, run=None, purge=None, probe=None, guard=None):
        self.lease_error = lease_error
        self.probe = probe if probe is not None else load_probe()
        self.run = run if run is not None else self.probe.command
        self.purge = purge if purge is not None else self._load(
            'tensor_vram_purge_runtime', self.CONTROL / 'vram_purge.py')
        self.guard = guard if guard is not None else self._load(
            'tensor_gpu_owner_guard', SCRIPT_DIR / 'tensor-gpu-lifecycle-guard.py')

    @staticmethod
    def _load(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module

    @contextmanager
    def idle_guard(self, epoch=None):
        try:
            with self.purge.standby_guard(self.RUN_DIR, epoch) as current:
                yield current
        except self.purge.StandbyEnded as exc:
            raise self.lease_error('Tensor is outside visual standby') from exc

    def _ctl(self, *args):
        return self.run(['/usr/bin/systemctl', '--user', *args])

    def _service(self, unit):
        return self.probe.service_state(unit, self.run)

    @staticmethod
    def _desktop_compute_unit(pid, *, proc_root=Path('/proc'), run=None):
        """Bind an exact installed executable to its supervised unit or local seat."""
        uid = os.geteuid()
        process = proc_root / str(pid)
        try:
            if process.stat().st_uid != uid:
                return None
            executable = os.readlink(process / 'exe')
            groups = (process / 'cgroup').read_text().splitlines()
        except OSError:
            return None  # Unknown evidence is not an exemption.
        prefix = f'0::/user.slice/user-{uid}.slice/user@{uid}.service/app.slice/'
        for unit, paths in DESKTOP_COMPUTE_EXES.items():
            if executable in paths and prefix + unit in groups:
                return unit
        # Hyprland's audio-start helper launches SwayOSD inside the seat's
        # session scope, not a separate systemd user service. Verify logind's
        # metadata rather than exempting an arbitrary process in that scope.
        if executable == '/usr/bin/swayosd-server' and run is not None:
            session_prefix = f'0::/user.slice/user-{uid}.slice/'
            for group in groups:
                if not group.startswith(session_prefix):
                    continue
                scope = group[len(session_prefix):]
                match = re.fullmatch(r'session-([A-Za-z0-9]+)\.scope', scope)
                if match is None:
                    continue
                expected = {'User': str(uid), 'Seat': 'seat0', 'Remote': 'no', 'Scope': scope,
                            'Type': 'wayland', 'State': 'active', 'Class': 'user'}
                try:
                    response = run(['/usr/bin/loginctl', 'show-session',
                                    *[f'--property={name}' for name in expected], match[1]])
                except (OSError, ValueError, subprocess.SubprocessError):
                    return None
                if dict(line.split('=', 1) for line in response.splitlines() if '=' in line) == expected:
                    return SWAYOSD_DESKTOP
        return None

    def unowned_compute(self, *, allow_managed_wallpaper=False):
        """Wallpaper is exempt only before stopping its own supervised unit."""
        allowed = {SWAYNC_UNIT, SWAYOSD_DESKTOP}
        if allow_managed_wallpaper:
            allowed.add(WALLPAPER_UNIT)
        return [pid for pid in self.probe.compute_pids(self.run)
                if self._desktop_compute_unit(pid, run=self.run) not in allowed]

    def prepare_desktop_compute(self, epoch):
        """Drain only supervised wallpaper clients before any broader reclaim."""
        stopped = ('inactive', 'failed')
        with self.idle_guard(epoch):
            if self._service(self.LLAMA_UNIT) not in stopped:
                raise self.lease_error('Unowned llama service is still running')
            if self.unowned_compute(allow_managed_wallpaper=True):
                raise self.lease_error('An unowned compute workload is still resident')
            state = self._service(WALLPAPER_UNIT)
            if state not in (*stopped, 'deactivating'):
                self._ctl('--no-block', 'stop', WALLPAPER_UNIT)
        # A renderer drain can outlast the probe's five-second command limit.
        # Do not hold the standby lock through the wait: keyboard wake can win.
        deadline = time.monotonic() + 20
        while True:
            with self.idle_guard(epoch):
                if self._service(WALLPAPER_UNIT) in stopped:
                    if self.unowned_compute():
                        raise self.lease_error('Compute workload still resident after wallpaper stop')
                    return
            if time.monotonic() >= deadline:
                raise self.lease_error('Wallpaper Engine did not stop within 20 seconds')
            time.sleep(.25)

    def prepare(self, resource, epoch):
        """Reclaim every admission; leave sizing and offload to the model runtime."""
        try:
            self.prepare_desktop_compute(epoch)
            count = self.purge.reclaim(self.RUN_DIR, epoch)
            # Keep Hyprland/Xwayland on the live seat: Ctrl+L depends on the
            # compositor. Desktop GPU apps are reclaimed above; zero display
            # VRAM requires a separate out-of-compositor wake mechanism.
            if count:
                print(f'IDLE VRAM reclamation signaled {count} desktop GPU clients', file=sys.stderr, flush=True)
            if self.unowned_compute():
                raise self.lease_error('An unowned compute workload is still resident')
        except self.purge.StandbyEnded as exc:
            raise self.lease_error('Tensor is outside visual standby') from exc
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise self.lease_error('GPU preparation will be retried') from exc

    def reblank_display(self, epoch):
        with self.idle_guard(epoch):
            try:
                desktop = self._load('tensor_vram_desktop', self.CONTROL / 'desktop.py')
                desktop.dispatch('hl.dsp.dpms({action="off"})')
            except (OSError, subprocess.SubprocessError) as exc:
                print(f'Standby display check deferred: {type(exc).__name__}',
                      file=sys.stderr, flush=True)

    def inspect_owner(self, identity):
        return self.guard.inspect_process(identity)

    def recover_workload(self, resource):
        """Drain only the service/model owned by the interrupted or finished job."""
        try:
            if resource == self.LLAMA_RESOURCE:
                if self._service(self.LLAMA_UNIT) not in ('inactive', 'failed'):
                    self._ctl('stop', self.LLAMA_UNIT)
                return self._service(self.LLAMA_UNIT) in ('inactive', 'failed')
            if resource and resource.startswith('ollama:'):
                return (not self.unowned_compute()
                        or self._drain_ollama(resource.split(':', 1)[1]))
            # TTS and MinerU execute synchronously in the worker control group.
            # systemd stops remaining children before restarting the worker.
            return True
        except (OSError, ValueError, subprocess.SubprocessError):
            return False

    @staticmethod
    def _drain_ollama(model):
        opener = build_opener(ProxyHandler({}))

        def loaded():
            with opener.open('http://127.0.0.1:11434/api/ps', timeout=3) as response:
                return any(m['name'] == model for m in json.load(response)['models'])

        if not loaded():
            return True
        data = json.dumps({'model': model, 'keep_alive': 0}).encode()
        with opener.open(Request('http://127.0.0.1:11434/api/generate', data=data,
                                 headers={'Content-Type': 'application/json'}), timeout=5) as response:
            response.read(65536)
        for _ in range(5):
            if not loaded():
                return True
            time.sleep(0.2)
        return False

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--required-free-mib', type=int, default=REQUIRED_FREE_MIB)
    parser.add_argument('--version', action='version', version='tensor-gpu-systemd-adapter stage2c-read-only')
    args = parser.parse_args()
    try:
        adapter = TensorDesktopBackend(required_free_mib=args.required_free_mib)
        result = adapter.snapshot()
    except (AdapterError, ValueError, OSError, subprocess.SubprocessError) as exc:
        print(json.dumps({'mode': 'read-only', 'verified': False, 'error': str(exc),
                          'warning': 'No service changes performed.'}, indent=2))
        return 1
    result = dict(result)
    result['adapter'] = 'systemd-nvidia-stage2c'
    result['live_control_enabled'] = False
    result['blocking_requirements'] = [
        'hermes ExecStopPost currently restarts wallpaper independently',
        'Hyprland session-start restarts wallpaper independently',
        'persistent leases require dead-owner recovery before activation',
        'uncoordinated direct Ollama clients are not admitted through this adapter',
    ]
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
