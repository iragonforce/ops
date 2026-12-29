#!/usr/bin/env python3
# Control visual standby while retaining live processes, network and SSH. See visual-standby.py(1) for source and integration details.
"""Visual standby only: never suspend, hibernate, or power off the host."""

if __name__ == "__main__":
    import sys as _ops_sys
    if _ops_sys.argv[1:] == ["--help"]:
        print('Control visual standby while retaining live processes, network and SSH.\nUsage: visual-standby.py  [ARGUMENT ...]\n\nSource: hosts/tensor/files/.local/share/tensor-control/visual-standby.py in ~/ops\nSee man visual-standby.py for the existing call sites and argument handling.')
        raise SystemExit(0)
import fcntl,importlib.util,json,os,pathlib,shlex,subprocess,sys,time,stat
from openrgb import OpenRGBClient
from openrgb.utils import RGBColor,ModeData,ModeFlags,ModeColors,ModeDirections
BASE=pathlib.Path(__file__).parent
def module(name):
    spec=importlib.util.spec_from_file_location(name,BASE/(name+'.py'))
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result);return result
rgb=module('tensor-rgb');desktop=module('desktop')
RUN=pathlib.Path('/run/user/1000');MARKER=RUN/'tensor-visual-standby.json'
SNAPSHOT=rgb.STATE/'visual-standby-snapshot.json'
PROFILE='TensorVisualResume'

def hub_profile_if_active(name):
    """Do not make standby depend on an intentionally disabled OpenLinkHub.

    An inactive service is not an instruction to start or reconfigure it.
    OpenRGB and OpenLinkHub may be replaced by independent native drivers.
    """
    try:
        result = subprocess.run(
            ['/usr/bin/systemctl', 'is-active', '--quiet', 'openlinkhub.service'],
            capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        print('OpenLinkHub state unavailable; skipping optional profile', file=sys.stderr)
        return False
    if result.returncode != 0:
        print('OpenLinkHub is inactive; skipping optional profile', file=sys.stderr)
        return False
    rgb.hub_profile(name)
    return True
def identity(d):
    metadata=d.metadata
    return (d.name,int(d.type),metadata.serial,metadata.location,metadata.description)
def native_snapshot(client):
    result=[]
    for device in client.devices:
        mode=device.modes[device.active_mode]
        mode.pack(client.comms._protocol_version)
        data=dict(vars(mode))
        if data['colors'] is not None:data['colors']=[[c.red,c.green,c.blue] for c in data['colors']]
        result.append({'identity':identity(device),'mode':data,'colors':[[c.red,c.green,c.blue] for c in device.colors]})
    return result
def mode_from_json(data):
    data=dict(data);data['flags']=ModeFlags(data['flags']);data['color_mode']=ModeColors(data['color_mode'])
    if data['direction'] is not None:data['direction']=ModeDirections(data['direction'])
    if data['colors'] is not None:data['colors']=[RGBColor(*c) for c in data['colors']]
    return ModeData(**data)
def save_json(path,data):
    temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(data)+'\n');temporary.chmod(0o600);temporary.replace(path)
def capture(snapshot_path=SNAPSHOT,profile=PROFILE,save_hub=True):
    # Save mode parameters and individual LED colors through the existing SDK.
    client=OpenRGBClient('127.0.0.1',6742,name='Tensor visual standby snapshot')
    try:
        # Persist active modes, effect parameters, and every LED color directly.
        # Avoid silent server saves and the SDK's older .orp binary format.
        native=native_snapshot(client)
        names=[d.name for d in client.devices]
    finally:client.disconnect()
    hub={}
    for sid,d in rgb.devices().items():
        live=d.get('DeviceProfile',{})
        hub[sid]={'original_path':live.get('Path'),'integration':bool(live.get('OpenRGBIntegration')),
                  'speed_profiles':live.get('SpeedProfiles',{}),
                  'active_profile':next((name for name,p in d.get('userProfiles',{}).items() if p.get('Active')),None)}
        if save_hub:rgb.olh('/userProfile',{'deviceId':sid,'userProfileName':profile},method='PUT')
    p=rgb.STATE/'rgb-state.json'
    result={'format':3,'time':time.time(),'native_controllers':names,'native_devices':native,'hub':hub,'bridge_colors':{},
            'logical_rgb':json.loads(p.read_text()) if p.exists() else None}
    result['profile']=profile
    save_json(snapshot_path,result);return result
def restore_hub(snapshot,original=False):
    available=rgb.devices()
    for sid,entry in snapshot['hub'].items():
        if sid not in available:raise RuntimeError('Saved OpenLinkHub controller is unavailable')
        profile=entry.get('active_profile') if original else None
        if not profile:
            profile=next((name for name,p in available[sid].get('userProfiles',{}).items()
                          if original and p.get('Path')==entry.get('original_path')),None)
        profile=profile or snapshot.get('profile',PROFILE)
        rgb.olh('/userProfile/change',{'deviceId':sid,'userProfileName':profile})
        rgb.olh('/color/setOpenRgbIntegration',{'deviceId':sid,'mode':0})
def restore_awake():
    """Wake uses OpenRGB Default plus the original native OLH user profiles."""
    snapshot=json.loads(SNAPSHOT.read_text())
    rgb.default_profile()
    restore_hub(snapshot,original=True)
    logical=snapshot.get('logical_rgb') or {}
    logical.update(state='ON',fans='awake-profile',openrgb_profile='Default',corsair_owner='OpenLinkHub')
    save_json(rgb.STATE/'rgb-state.json',logical)
def restore(snapshot_path=SNAPSHOT,default_fans=True):
    snapshot=json.loads(snapshot_path.read_text())
    profile=snapshot.get('profile',PROFILE)
    client=OpenRGBClient('127.0.0.1',6742,name='Tensor visual standby restore')
    try:
        if sorted(d.name for d in client.devices)!=sorted(snapshot['native_controllers']):
            raise RuntimeError('RGB controller inventory changed; saved state retained')
        if snapshot.get('format')==3:
            saved=snapshot['native_devices']
            current={identity(d):d for d in client.devices}
            if set(current)!=set(tuple(d['identity']) for d in saved):raise RuntimeError('RGB device identities changed')
            for old in saved:
                device=current[tuple(old['identity'])]
                colors=old['colors']
                # Older snapshots predate the GPU holder on motherboard header 1.
                if (device.name=='ASUS ROG STRIX X870-A GAMING WIFI' and
                    len(colors)==3 and len(device.colors)==13):
                    colors=colors+[[0,0,0]]*10
                if len(colors)!=len(device.colors):raise RuntimeError('RGB LED inventory changed')
                device.set_colors([RGBColor(*c) for c in colors])
                # Restore effect speed/direction/colors as well as its mode ID.
                device.set_mode(mode_from_json(old['mode']))
        elif any(p.name.lower()==profile.lower() for p in client.profiles):
            client.load_profile(profile)
        elif snapshot.get('logical_rgb',{}).get('state')=='OFF':
            # Repair the first-generation snapshot whose server save silently
            # failed. Its recorded state was off; no prior effect is recoverable.
            for device in client.devices:
                device.set_colors([RGBColor(0,0,0) for _ in device.colors])
                mode=next((m for m in device.modes if m.name.lower()=='off'),None)
                if mode is None:mode=next((m for m in device.modes if m.name.lower()=='direct'),None)
                if mode is None:raise RuntimeError('No safe off mode for controller')
                device.set_mode(mode)
            print('Recovered legacy snapshot using its recorded RGB-off state')
        else:raise RuntimeError('Legacy native RGB snapshot is missing; prior lighting cannot be reconstructed')
    finally:client.disconnect()
    restore_hub(snapshot)
    if default_fans:rgb.fans(False)
    logical=snapshot.get('logical_rgb')
    if logical is not None:
        if default_fans:logical['fans']='default'
        save_json(rgb.STATE/'rgb-state.json',logical)

import signal

PROCESS_STATE = RUN / 'tensor-visual-standby-wallpapers.json'

def wallpaper_info(pid):
    proc = pathlib.Path('/proc') / str(pid)
    try:
        if proc.stat().st_uid != os.getuid():
            return None
        executable = os.readlink(proc / 'exe').removesuffix(' (deleted)')
        if pathlib.Path(executable).name != 'linux-wallpaperengine':
            return None
        fields = (proc / 'stat').read_text().rsplit(')', 1)[1].split()
        return {'pid': int(pid), 'starttime': fields[19], 'state': fields[0]}
    except (OSError, IndexError, ValueError):
        return None

def resume_wallpapers():
    if not PROCESS_STATE.exists():
        return

    snapshot = json.loads(PROCESS_STATE.read_text())
    for entry in snapshot['processes']:
        info = wallpaper_info(entry['pid'])
        if info and info['starttime'] == entry['starttime']:
            try:
                os.kill(entry['pid'], signal.SIGCONT)
            except ProcessLookupError:
                pass

    PROCESS_STATE.unlink()
    # A GPU job may have stopped the systemd wallpaper unit entirely.
    # gpu-app-session restores that unit only after its lease is released.


CPU_HELPER = '/usr/local/sbin/tensor-standby-cpu'

def cpu_power(action):
    result = subprocess.run(
        ['sudo', '-n', CPU_HELPER, action],
        capture_output=True, text=True, timeout=20
    )
    if result.returncode:
        raise RuntimeError(
            f'CPU {action} failed: '
            + (result.stderr.strip() or result.stdout.strip())
        )
    if result.stdout.strip():
        print(result.stdout.strip())


GPU_STATE = RUN / 'tensor-visual-standby-gpu.json'

def gpu_uuid():
    result = subprocess.run(
        ['/usr/bin/nvidia-smi', '-i', '0',
         '--query-gpu=uuid', '--format=csv,noheader'],
        capture_output=True, text=True, check=True, timeout=10
    )
    return result.stdout.strip()

def gpu_power(action):
    if action == 'enter':
        uuid = gpu_uuid()
        if GPU_STATE.exists():
            saved = json.loads(GPU_STATE.read_text())
            if saved.get('uuid') != uuid:
                raise RuntimeError('GPU identity changed')
        else:
            # Persist recovery intent before applying the clock restriction.
            save_json(GPU_STATE, {
                'version': 1,
                'uuid': uuid,
                'restore': 'automatic'
            })
        flags = ['-lgc', '600,1200']

    elif action == 'resume':
        if not GPU_STATE.exists():
            return
        saved = json.loads(GPU_STATE.read_text())
        if saved.get('uuid') != gpu_uuid():
            raise RuntimeError('GPU identity changed')
        flags = ['-rgc']

    else:
        raise ValueError('Unsupported GPU action')

    result = subprocess.run(
        ['sudo', '-n', '/usr/bin/nvidia-smi', '-i', '0', *flags],
        capture_output=True, text=True, timeout=20
    )
    if result.returncode:
        raise RuntimeError(
            'NVIDIA clock operation failed: '
            + (result.stderr.strip() or result.stdout.strip())
        )

    if action == 'resume':
        GPU_STATE.unlink()
        print('GPU automatic graphics clocks restored')
    else:
        print('GPU graphics clocks limited to 600-1200 MHz')

def wake_displays():
    expected = {entry['name'] for entry in json.loads(desktop.hypr('-j', 'monitors'))}
    for _ in range(2):
        desktop.wake()
        awake = {entry['name'] for entry in json.loads(desktop.hypr('-j', 'monitors'))
                 if entry.get('dpmsStatus')}
        if awake and expected.issubset(awake):
            return
    raise RuntimeError('Displays did not return to DPMS on after two wake requests')


def restore_default_profile():
    """Request the resident profile, then verify its LEDs on a fresh SDK connection."""
    profile = pathlib.Path.home() / '.config/OpenRGB/profiles/Default.json'
    try:
        expected = json.loads(profile.read_text())['controllers']
        client = OpenRGBClient('127.0.0.1', 6742, name='Tensor resume')
        try:
            client.load_profile('Default')
            # LOAD_PROFILE is asynchronous. Reusing this connection can stall
            # on the outstanding packet; a successful send alone proves nothing.
            deadline = time.monotonic() + 1.5
            while time.monotonic() < deadline:
                time.sleep(.08)
                probe = OpenRGBClient('127.0.0.1', 6742, name='Tensor resume readback')
                try:
                    if (expected and len(probe.devices) == len(expected) and all(
                            device.name == saved['name']
                            and device.metadata.serial == saved.get('serial', '')
                            and device.colors and saved['colors'] == [
                                c.red | c.green << 8 | c.blue << 16 for c in device.colors]
                            for device, saved in zip(probe.devices, expected))):
                        return
                finally:
                    probe.disconnect()
        finally:
            client.disconnect()
    except Exception as exc:
        print(f'OpenRGB server profile unavailable: {type(exc).__name__}', file=sys.stderr)
    # Retain the old bounded loader and its failure/retry semantics on drift.
    rgb.saved_profile('Default')


def restore_standby(*, on_ready=None):
    # A failed first wake must not lose the epoch that identifies the desktop
    # snapshot and the GPU termination journal. Persist it BEFORE changing the
    # marker to "recovering", and keep it until every recovery step succeeds.
    epoch_file = RUN / 'tensor-visual-standby-recovery.json'
    marker_state = MARKER.read_text().strip()
    epoch = None
    boot_id = pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    if marker_state == 'standby':
        epoch = MARKER.stat().st_mtime_ns
        save_json(epoch_file, {'version': 1, 'uid': os.geteuid(),
                               'boot_id': boot_id, 'epoch_ns': epoch})
    elif marker_state == 'recovering':
        try:
            fd = os.open(epoch_file, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        except FileNotFoundError:
            # Legacy recovery markers predate durable epoch records.
            pass
        else:
            with os.fdopen(fd, 'r') as saved_file:
                meta = os.fstat(saved_file.fileno())
                if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.geteuid()
                        or stat.S_IMODE(meta.st_mode) != 0o600):
                    raise RuntimeError('Untrusted standby recovery record')
                saved = json.load(saved_file)
            if (not isinstance(saved, dict) or saved.get('version') != 1
                    or saved.get('uid') != os.geteuid()
                    or saved.get('boot_id') != boot_id
                    or type(saved.get('epoch_ns')) is not int
                    or saved['epoch_ns'] <= 0):
                raise RuntimeError('Invalid standby recovery epoch')
            epoch = saved['epoch_ns']
    # Preserve recovery intent while turning off background admission.
    MARKER.write_text('recovering\n')
    # Independent recovery: one failed component cannot block another.
    steps = [
        ('GPU', lambda: gpu_power('resume')),
        ('CPU', lambda: cpu_power('resume')),
        ('Wallpaper Engine', resume_wallpapers),
        ('Displays', wake_displays),
        ('OpenRGB', restore_default_profile),
        ('OpenLinkHub', lambda: hub_profile_if_active('default')),
    ]
    errors = []

    for name, operation in steps:
        # All critical operations succeeded. Allow the verified app worker to
        # run during lighting only; retain the retry marker on any failure.
        if name == 'OpenRGB' and not errors and epoch is not None and on_ready:
            on_ready(epoch, epoch_file)
        try:
            operation()
        except Exception as error:
            message = f'{name}: {error}'
            errors.append(message)
            print('Recovery failed: ' + message, file=sys.stderr)

    if errors:
        # Revoke early recovery permission; keep the epoch for explicit retry.
        if epoch is not None:
            save_json(epoch_file, {'version': 1, 'uid': os.geteuid(),
                                   'boot_id': boot_id, 'epoch_ns': epoch})
        raise RuntimeError('Incomplete standby recovery: ' + '; '.join(errors))

    MARKER.unlink(missing_ok=True)
    epoch_file.unlink(missing_ok=True)
    (RUN / 'hypr-locked-dpms-off').unlink(missing_ok=True)
    # Wallpaper Engine may still be stopped by a GPU lease: avoid claiming
    # success until the post-lease session worker verifies the actual renderer.
    return epoch

def wake_gpu_queue():
    worker = BASE.parent / 'tensor-gpu/tensor_gpu_embedding.py'
    if not worker.is_file():
        return
    try:
        subprocess.run(['/usr/bin/python3', '-B', str(worker), 'wake'],
                       check=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        print('Standby entered; GPU queue wake failed', file=sys.stderr)


def main(action):
    os.umask(0o077)
    restored_epoch = None
    queued = False

    def desktop_ready(epoch, epoch_file):
        nonlocal queued
        session = module('gpu-app-session')
        try:
            if not session.has_reclamation(epoch, run_dir=RUN):
                return
            session.supersede_legacy_restore(epoch, run_dir=RUN)
            save_json(epoch_file, {'version': 1, 'uid': os.geteuid(),
                                   'boot_id': pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
                                   'epoch_ns': epoch, 'desktop_ready_ns': MARKER.stat().st_mtime_ns})
            # Do not drop exclusion against a new entry or a reclaim. A
            # contended conversion must never wait while holding rgb.lock.
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            queued = session.request_session_restore(epoch, run_dir=RUN, early=True)
        except BlockingIOError:
            raise RuntimeError('Concurrent standby transition; retry wake')
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            print(f'Early session queue unavailable: {type(error).__name__}', file=sys.stderr)

    with open(RUN / 'tensor-visual-standby.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_SH if action in ('status', 'standby-epoch') else fcntl.LOCK_EX)

        if action == 'status':
            if not MARKER.exists():
                print('awake')
            else:
                # An empty marker from the older implementation is valid standby.
                print('visual standby' if MARKER.read_text().strip() in ('', 'standby')
                      else 'standby recovery pending')
            return

        if action == 'standby-epoch':
            try:
                with MARKER.open() as marker:
                    if marker.read().strip() == 'standby':
                        print(os.fstat(marker.fileno()).st_mtime_ns)
            except FileNotFoundError:
                pass
            return

        if action == 'resume' and not MARKER.exists():
            return

        with open(rgb.STATE / 'rgb.lock', 'w') as rgb_lock:
            fcntl.flock(rgb_lock, fcntl.LOCK_EX)

            if action == 'enter':
                # Read live application presence before blanking any display.
                # Do not use old reclamation journals as a session-restoration list.
                app_session = module('gpu-app-session')
                app_session.capture_pre_standby(run_dir=RUN)
                MARKER.write_text('entering\n')

                try:
                    desktop.dispatch('hl.dsp.dpms({action="off"})')
                    rgb.saved_profile('Off')
                    hub_profile_if_active('Off')
                    cpu_power('enter')
                    gpu_power('enter')
                    MARKER.write_text('standby\n')
                    app_session.bind_standby_epoch(MARKER.stat().st_mtime_ns, run_dir=RUN)
                except BaseException:
                    print(
                        'Standby entry failed; attempting recovery',
                        file=sys.stderr
                    )
                    try:
                        restore_standby()
                    except BaseException as error:
                        print(
                            f'Automatic recovery incomplete: {error}',
                            file=sys.stderr
                        )
                    raise

                # Successful standby entry is intentionally quiet.

            elif action == 'resume':
                restored_epoch = restore_standby(on_ready=desktop_ready)
                if restored_epoch is not None and not queued:
                    # Invalidate pending earlier epochs *before* dropping the
                    # exclusive standby lock. A stale worker can never win the
                    # gap between display wake and the new restore request.
                    module('gpu-app-session').supersede_legacy_restore(
                        restored_epoch, run_dir=RUN)

            else:
                raise SystemExit('Use enter, resume, or status')

    # The worker queries hibernate status, which takes the same standby lock.
    if action == 'enter':
        wake_gpu_queue()
    elif action == 'resume':
        # Never block display wake on application restoration. This transient
        # systemd worker retries until the GPU lease is normal and owns no
        # workload. No process is relaunched from a saved command line.
        if restored_epoch is not None and not queued:
            try:
                app_session = module('gpu-app-session')
                if app_session.session_present(restored_epoch, run_dir=RUN):
                    app_session.request_session_restore(restored_epoch, run_dir=RUN)
                else:
                    # Legacy epoch captured before pre-standby session snapshots existed.
                    app_restore = module('gpu-app-restore')
                    app_restore.request_restore(restored_epoch, run_dir=RUN)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                print(f'GPU application restore request deferred: {type(error).__name__}',
                      file=sys.stderr)
        # Hyprland supplies its own Wayland and audio session environment.
        script = pathlib.Path.home() / '.config/hypr/scripts/audio-start.sh'
        try:
            desktop.dispatch('hl.dsp.exec_cmd(' + json.dumps(f'{shlex.quote(str(script))} --standby-resume') + ')')
        except (OSError, subprocess.SubprocessError) as error:
            print(f'SwayOSD recovery request failed: {type(error).__name__}', file=sys.stderr)

if __name__=='__main__':main(sys.argv[1] if len(sys.argv)>1 else 'enter')
