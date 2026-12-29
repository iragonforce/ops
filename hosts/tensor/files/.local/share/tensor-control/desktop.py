#!/usr/bin/env python3
# Control the configured desktop/display state through the existing tensor-control implementation. See desktop.py(1) for source and integration details.
"""Use Tensor's live Hyprland session and keep one visible secondary btop."""

if __name__ == "__main__":
    import sys as _ops_sys
    if _ops_sys.argv[1:] == ["--help"]:
        print('Control the configured desktop/display state through the existing tensor-control implementation.\nUsage: desktop.py  [ARGUMENT ...]\n\nSource: hosts/tensor/files/.local/share/tensor-control/desktop.py in ~/ops\nSee man desktop.py for the existing call sites and argument handling.')
        raise SystemExit(0)
import json,os,pathlib,subprocess,sys,time,fcntl
def env():
    e=os.environ.copy()
    e.setdefault('XDG_RUNTIME_DIR',f'/run/user/{os.getuid()}')
    # Discover the compositor directly. Desktop wake must not depend on a
    # responsive systemd user manager or its D-Bus connection.
    try:
        instances=json.loads(subprocess.check_output(['hyprctl','-j','instances'],env=e,text=True,timeout=3))
        live=max(instances,key=lambda instance:instance['time'])
        e['HYPRLAND_INSTANCE_SIGNATURE']=live['instance']
        e['WAYLAND_DISPLAY']=live['wl_socket']
        e.setdefault('DISPLAY',':0')
        return e
    except (subprocess.SubprocessError,ValueError,KeyError):
        pass
    try:
        out=subprocess.check_output(['systemctl','--user','show-environment'],env=e,text=True,timeout=3)
    except subprocess.SubprocessError:
        return e
    for line in out.splitlines():
        if '=' in line:
            k,v=line.split('=',1)
            if k in ['HYPRLAND_INSTANCE_SIGNATURE','WAYLAND_DISPLAY','DISPLAY','XDG_RUNTIME_DIR']:e[k]=v
    return e
E=env()
STANDBY = pathlib.Path(f'/run/user/{os.getuid()}/tensor-visual-standby.json')
DPMS_ON = 'hl.dsp.dpms({action="on"})'

def hypr(*args):return subprocess.check_output(['hyprctl',*args],env=E,text=True,timeout=8).strip()
def power_log(message):
    try:
        subprocess.run(['/usr/bin/logger', '-t', 'power-state', '--', message],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1)
    except (OSError, subprocess.SubprocessError):
        pass  # Never let diagnostics block display operations.
def dispatch(expression):
    action = {'hl.dsp.dpms({action="on"})': 'on', 'hl.dsp.dpms({action="off"})': 'off'}.get(expression)
    if action:
        power_log(f'event=dpms-request action={action}')
    try:
        result = hypr('eval','hl.dispatch('+expression+')')
    except (OSError, subprocess.SubprocessError) as error:
        if action:
            power_log(f'event=dpms-reply action={action} result={type(error).__name__}')
        raise
    if action:
        power_log(f'event=dpms-reply action={action} result={"ok" if result == "ok" else "other"}')
    return result
def display_state(monitors):
    return ','.join(f'{m["name"]}:{"on" if m.get("dpmsStatus") else "off"}'
                    for m in monitors) or 'none'
def reset_secondary(monitor=None):
    m=monitor or next((m for m in json.loads(hypr('-j','monitors')) if m['name']=='DP-3'),None)
    if not m or 'LG Ultra HD' not in m.get('description',''):return
    # A real mode transition reinitializes the AMD display pipeline after DPMS.
    mode='3840x2160@60'
    alt=next((x for x in m.get('availableModes',[]) if x.startswith(f'{m["width"]}x{m["height"]}@30.')),None)
    if alt is None:return
    def apply(value):
        rule='hl.monitor({output="DP-3",mode='+json.dumps(value)+',position='+json.dumps(f'{m["x"]}x{m["y"]}')+',scale='+str(m['scale'])+',transform='+str(m['transform'])+',vrr=0,bitdepth=8,cm="srgb"})'
        return hypr('eval',rule)
    try:
        apply(alt.removesuffix('Hz'));time.sleep(1)
    finally:apply(mode)
def wake():
    dispatch(DPMS_ON)
    # Avoid repeated 30/60 Hz transitions on wake. Synchronization is handled
    # by the compositor backend; an explicit manual repair remains available.
    for _ in range(30):
        monitors=json.loads(hypr('-j','monitors'))
        if all(m.get('dpmsStatus') for m in monitors):break
        time.sleep(.1)
    power_log(f'event=dpms-readback outputs={display_state(monitors)}')
def ultrawide_center(monitors):
    for monitor in monitors:
        if (monitor.get('width'), monitor.get('height')) != (3440, 1440):
            continue
        if monitor.get('disabled') or not monitor.get('dpmsStatus'):
            continue
        width, height = monitor['width'], monitor['height']
        if monitor['transform'] % 2:
            width, height = height, width
        scale = monitor['scale']
        return (monitor['name'], round(monitor['x'] + width / scale / 2),
                round(monitor['y'] + height / scale / 2))
    return None


def place_resume_cursor(center):
    name, x, y = center
    try:
        dispatch(f'hl.dsp.cursor.move({{x={x},y={y}}})')
        position = json.loads(hypr('-j', 'cursorpos'))
        placed = position.get('x') == x and position.get('y') == y
    except (OSError, ValueError, subprocess.SubprocessError):
        placed = False
    power_log(f'event=resume-cursor output={name} result={"placed" if placed else "unconfirmed"}')



def wake_stable(*, resume_cursor=False):
    """Retry a user-requested wake if the outputs turn off again after DPMS on."""
    settle = 15  # The monitor daemon's sleep link-flap window is 15 seconds.
    deadline = time.monotonic() + 34
    next_request = 0
    attempts = 0
    stable_since = None
    expected = set()
    enabled = []
    placed_center = None
    while time.monotonic() < deadline:
        if STANDBY.exists():
            power_log('event=dpms-settle result=cancelled reason=new-standby')
            return
        try:
            monitors = json.loads(hypr('-j', 'monitors', 'all'))
        except (OSError, ValueError, subprocess.SubprocessError):
            stable_since = None
            time.sleep(.75)
            continue
        enabled = [entry for entry in monitors if not entry.get('disabled')
                   and entry['name'] != 'FALLBACK']
        if resume_cursor:
            center = ultrawide_center(enabled)
            if center is None:
                placed_center = None
            elif center != placed_center and not STANDBY.exists():
                place_resume_cursor(center)
                placed_center = center
        expected.update(entry['name'] for entry in enabled)
        awake = {entry['name'] for entry in enabled if entry.get('dpmsStatus')}
        now = time.monotonic()
        if expected and expected <= awake:
            if stable_since is None:
                stable_since = now
            if now - stable_since >= settle:
                power_log(f'event=dpms-settle result=stable attempts={attempts} outputs={display_state(enabled)}')
                if not STANDBY.exists():
                    bars()
                return
        else:
            stable_since = None
            if now >= next_request and attempts < 4 and not STANDBY.exists():
                attempts += 1
                power_log(f'event=dpms-settle result=retry attempt={attempts} outputs={display_state(enabled)}')
                try:
                    dispatch(DPMS_ON)
                except (OSError, subprocess.SubprocessError):
                    pass  # The dispatch wrapper already logged the failure.
                next_request = time.monotonic() + 3
        time.sleep(.75)
    power_log(f'event=dpms-settle result=timeout attempts={attempts} outputs={display_state(enabled)}')
    if any(entry.get('dpmsStatus') for entry in enabled) and not STANDBY.exists():
        bars()
    raise RuntimeError('Displays did not stay awake; inspect power-state logs')

def wake_if_off():
    # Ctrl+L remains non-consuming; leave an already-awake desktop untouched.
    monitors = json.loads(hypr('-j', 'monitors', 'all'))
    enabled = [entry for entry in monitors if not entry.get('disabled') and entry['name'] != 'FALLBACK']
    if not enabled or any(m.get('dpmsStatus') is False for m in enabled):
        power_log(f'event=standby-key key=ctrl action=wake-displays reason=no-standby-marker outputs={display_state(monitors)}')
        wake_stable()
def bars():
    try:
        # The session worker normally restores the bar first. If a long GPU
        # job is still running, even the late display fallback must defer.
        gate = pathlib.Path(__file__).with_name('gpu-app-restore.py')
        if subprocess.run([sys.executable, '-B', str(gate), '--startup-admit'],
                          env=E, timeout=3).returncode != 0:
            return
        # Ensure the singleton bar is up without restarting a healthy renderer.
        subprocess.run(['systemctl','--user','start','quickshell-bar.service'],env=E,check=True,timeout=5)
    except (OSError, subprocess.SubprocessError) as error:
        # Display/RGB recovery must continue if the bar's manager is unavailable.
        print(f'Quickshell bar start failed: {type(error).__name__}',file=sys.stderr)
def btop():
    lock=open('/run/user/1000/tensor-btop.lock','w');fcntl.flock(lock,fcntl.LOCK_EX)
    monitors=json.loads(hypr('-j','monitors'))
    secondary=next((m for m in monitors if m['name']=='DP-3'),None)
    if not secondary:return
    clients=json.loads(hypr('-j','clients'))
    matches=[c for c in clients if c.get('class')=='com.btop.term']
    if not matches:
        subprocess.Popen(['ghostty','--class=com.btop.term','-e','btop'],env=E,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        for _ in range(40):
            matches=[c for c in json.loads(hypr('-j','clients')) if c.get('class')=='com.btop.term']
            if matches:break
            time.sleep(.1)
    dispatch('hl.dsp.workspace.move({workspace="10",monitor="DP-3"})')
    for c in matches:dispatch('hl.dsp.window.move({workspace="10",window='+json.dumps('address:'+c['address'])+',follow=false})')
    focused=next((m['name'] for m in monitors if m.get('focused')), 'DP-5')
    dispatch('hl.dsp.focus({monitor="DP-3"})');dispatch('hl.dsp.focus({workspace="10"})')
    dispatch('hl.dsp.focus({monitor='+json.dumps(focused)+'})')
if __name__=='__main__':
    action=sys.argv[1] if len(sys.argv)>1 else 'btop'
    if action=='btop':btop()
    elif action=='on':wake();bars();btop()
    elif action=='wake-if-off':wake_if_off()
    elif action=='wake-stable':wake_stable()
    elif action=='resume-displays':wake_stable(resume_cursor=True)
    elif action=='bars':bars()
    elif action=='repair-display':reset_secondary();btop()
    elif action=='off':dispatch('hl.dsp.dpms({action="off"})')
    else:raise SystemExit('Use btop, on, wake-if-off, wake-stable, resume-displays, bars, repair-display, or off')
