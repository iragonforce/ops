#!/usr/bin/env bash
# Run the existing host-specific Hyprland session startup integration. See session-start.sh(1) for source and integration details.
if [ "${1-}" = '--help' ] && [ "$#" -eq 1 ]; then
  cat <<'OPS_USAGE_TEXT'
Run the existing host-specific Hyprland session startup integration.
Usage: session-start.sh  [ARGUMENT ...]

Source: hosts/tensor/files/.config/hypr/scripts/session-start.sh in ~/ops
See man session-start.sh for the existing call sites and argument handling.
OPS_USAGE_TEXT
  exit 0
fi
set -euo pipefail

# Hyprland session bootstrap.
# This script is the single place that launches long-running desktop helpers and startup apps.
# Hyprland launches this once from its active configuration.

export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin:$PATH"

# Some helpers still expect DISPLAY to exist. Provide :0 when an X socket is available.
if [[ -z "${DISPLAY:-}" && -S /tmp/.X11-unix/X0 ]]; then
  export DISPLAY=:0
fi

# Per-service logs land here so startup failures can be inspected without journalctl noise.
LOGDIR="$HOME/.local/state/hypr"
mkdir -p "$LOGDIR"

# Start an exact command only if that exact command line is not already running.
# Use this for simple executables that do not need shell expansion.
run_once() {
  local name="$1"
  shift
  if pgrep -u "$USER" -fx "$*" >/dev/null 2>&1; then
    return 0
  fi
  nohup "$@" >>"$LOGDIR/${name}.log" 2>&1 &
}

# Start a shell command only if a matching process is not already running.
# Use this when the command needs quoting, env vars, pipes, or shell syntax.
run_shell_once() {
  local name="$1"
  shift
  if pgrep -u "$USER" -f "$*" >/dev/null 2>&1; then
    return 0
  fi
  nohup bash -lc "$*" >>"$LOGDIR/${name}.log" 2>&1 &
}

# Attach placement to the startup launch, not to every window of that class.
# Commands are literals from this script (never external input).
run_in_workspace() {
  local workspace="$1" name="$2" command="$3" class="${4:-}" timeout="${5:-60}"
  local launch="hl.exec_cmd([==[$command >>\"$LOGDIR/${name}.log\" 2>&1]==], { workspace = '$workspace silent', focus_on_activate = false })"
  hyprctl eval "$launch" >>"$LOGDIR/${name}-placement.log" 2>&1 || return
  [[ -n "$class" ]] || return 0
  # Electron can detach from the launch PID. Move its first startup window
  # once, if needed, without leaving a rule that catches later launches.
  (
    local deadline=$((SECONDS + timeout)) address
    while (( SECONDS < deadline )); do
      address=$(hyprctl -j clients | jq -r --arg class "$class" \
        'first(.[] | select((.initialClass | ascii_downcase) == $class) | .address) // empty')
      if [[ "$address" =~ ^0x[0-9a-fA-F]+$ ]]; then
        hyprctl dispatch "hl.dsp.window.move({ workspace='$workspace', window='address:$address', follow=false })"
        exit
      fi
      sleep 1
    done
    printf 'Timed out waiting for %s\n' "$class"
  ) >>"$LOGDIR/${name}-placement.log" 2>&1 &
}

# Export the live graphical-session variables so systemd user services and DBus-activated apps
# inherit the correct Wayland/NVIDIA environment.
dbus-update-activation-environment --systemd WAYLAND_DISPLAY XDG_CURRENT_DESKTOP GBM_BACKEND __GLX_VENDOR_LIBRARY_NAME LIBVA_DRIVER_NAME NVD_BACKEND >>"$LOGDIR/dbus-env.log" 2>&1 || true
systemctl --user import-environment WAYLAND_DISPLAY XDG_CURRENT_DESKTOP DISPLAY XAUTHORITY HYPRLAND_INSTANCE_SIGNATURE >>"$LOGDIR/import-environment.log" 2>&1 || true

# Keep MX Master 3 settings and gestures active in this graphical session.
# Solaar is managed by solaar.service

sleep 0.2

# XWayland normalizes monitor coordinates and may otherwise treat the leftmost 4K
# output as primary. Set the ultrawide primary flag after XWayland is available.
if command -v xrandr >/dev/null 2>&1; then
  (sleep 1; DISPLAY="${DISPLAY:-:0}" xrandr --output DP-5 --primary) >>"$LOGDIR/xrandr-primary.log" 2>&1 &
fi

# Mirror the Windows Wallpaper Engine browser's choices using a native Wayland renderer.
systemctl --user restart wallpaper-engine-sync.service >>"$LOGDIR/wallpaper-engine-sync.log" 2>&1 || true

# Notification center used by the time module and desktop notifications.
systemctl --user start swaync.service >>"$LOGDIR/swaync.log" 2>&1 || true
sleep 0.2

# Authentication agent needed by polkit prompts from GUI apps.
run_shell_once polkit '/usr/lib/polkit-gnome/polkit-gnome-authentication-agent-1'
sleep 0.2

# Clipboard history watchers for text and image payloads.
run_shell_once cliphist-text 'wl-paste --type text --watch cliphist -max-items 10000 store'
run_shell_once cliphist-image 'wl-paste --type image --watch cliphist -max-items 10000 store'
sleep 0.2

# Eww widget backend.
run_once eww-daemon eww daemon
sleep 0.2

# Waybar launcher script handles output detection and bar startup.
if ! pgrep -u "$USER" -x waybar >/dev/null 2>&1; then
  nohup ~/.config/hypr/scripts/start-waybar.sh >>"$LOGDIR/waybar.log" 2>&1 &
fi
sleep 0.2

sleep 0.2

# Idle daemon enforces lock/screen-off timers.
# Hypridle starts automatically through graphical-session.target
sleep 0.2

# OpenRGB is managed by systemd.
# Keep focus tracking independent of RGB initialization.
run_shell_once focus-daemon 'python3 ~/.config/eww/scripts/focus_daemon.py'

sleep 0.5

# RGB and fan profile persistence starts through openrgb.service.
run_in_workspace 5 xppentablet '"$HOME/.local/bin/xppentablet" --background'

sleep 0.5

# BEGIN Keycue overlay startup
# Separate Quickshell instance; does not replace the existing desktop bar.
keycue_qml="$HOME/src/keycue/keycue/qml/shell.qml"

if [[ -r "$keycue_qml" ]] && command -v qs >/dev/null 2>&1; then
  if ! pgrep -u "$USER" -f "qs -p $HOME/src/keycue/keycue/qml/shell\\.qml" >/dev/null 2>&1; then
    nohup env       KEYCUE_DEMO=0       PYTHONPATH="$HOME/src/keycue${PYTHONPATH:+:$PYTHONPATH}"       /usr/bin/qs -p "$keycue_qml"       >>"$LOGDIR/keycue.log" 2>&1 &
  fi
fi
# END Keycue overlay startup

# Startup apps are suppressed while a GPU lease or standby marker is active.
# Ultrawide startup: 1 zsh, 2 Obsidian, 3 Zen, 4 Steam, 5 ChatGPT, 6 Hermes.
if /usr/bin/python3 -B "$HOME/.local/share/tensor-control/gpu-app-restore.py" --startup-admit; then
run_in_workspace 1 ghostty-main 'ghostty -e /usr/bin/zsh -l'
run_in_workspace 2 obsidian '"$HOME/.local/bin/obsidian-gpu"'
run_in_workspace 3 zen-browser 'zen-browser'
run_in_workspace 4 steam 'env __NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia DRI_PRIME=1 DISPLAY="${DISPLAY:-:0}" steam'
run_in_workspace 5 chatgpt '/usr/bin/chatgpt' 'chatgpt'
run_in_workspace 6 hermes-desktop '"$HOME/.local/bin/hermes" desktop' 'com.nousresearch.hermes' 600
# Launch the Wallpaper Engine picker after Steam; native wallpapers start earlier above.
run_in_workspace 5 wallpaper-engine-browser '"$HOME/.local/bin/wallpaper-engine-browser"'
run_in_workspace 5 tailscale-gui 'tailscale-gui'
run_in_workspace 5 bambu-studio 'flatpak run com.bambulab.BambuStudio'
# Only btop launches on the secondary monitor, on workspace 10.
/usr/bin/python3 /home/iragonforce/.local/share/tensor-control/desktop.py btop >>"$LOGDIR/btop-placement.log" 2>&1 &
else
  printf '%s\n' 'GPU lease or standby active: skipping automatic app startup' >>"$LOGDIR/gpu-autostart.log"
fi
