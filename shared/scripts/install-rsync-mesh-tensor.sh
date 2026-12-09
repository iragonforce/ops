#!/usr/bin/env bash
# Tensor's independent direct Tailscale edge to Qubit.
set -euo pipefail

if [[ $(id -un) != iragonforce || $(hostname -s) != tensor ]]; then
  printf 'Run as iragonforce on tensor.\n' >&2
  exit 2
fi

repo="${OPS_REPO:-$HOME/ops}"
source_script="$repo/shared/scripts/rsync-mesh-sync.sh"
[[ -f "$source_script" ]] || {
  printf 'Missing %s; pull ops first.\n' "$source_script" >&2
  exit 1
}
# SSH identities are loaded from existing Host aliases in ~/.ssh/config.
# Preflight ignores SSH_AUTH_SOCK because the unattended systemd service
# cannot assume an interactive agent is available.

mkdir -p "$HOME/rsync/.rsync-mesh-conflicts"
if ! env -u SSH_AUTH_SOCK -u SSH_ASKPASS ssh -o HostName=100.103.67.56 \
    -o ProxyCommand=none -o ProxyJump=none \
    -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=5 \
    iragonforce@qubit \
    'mkdir -p "$HOME/rsync/.rsync-mesh-conflicts" && command -v rsync >/dev/null && test -w "$HOME/rsync"'; then
  printf 'Qubit remote prerequisite check failed.\n' >&2
  exit 1
fi

# User units do not require root. Enable lingering for headless boot operation
# separately (sudo loginctl enable-linger iragonforce).
# Prevent an older timer run from reintroducing deleted files during upgrade.
systemctl --user stop rsync-mesh.timer || true
systemctl --user stop rsync-mesh.service || true
install -D -m 0755 "$repo/shared/scripts/rsync-mesh-engine.py" "$HOME/.local/bin/rsync-mesh-engine.py"
install -D -m 0755 "$source_script" "$HOME/.local/bin/rsync-mesh-sync"
install -D -m 0644 \
  "$repo/hosts/tensor/files/home/iragonforce/.config/systemd/user/rsync-mesh.service" \
  "$HOME/.config/systemd/user/rsync-mesh.service"
install -D -m 0644 \
  "$repo/hosts/tensor/files/home/iragonforce/.config/systemd/user/rsync-mesh.timer" \
  "$HOME/.config/systemd/user/rsync-mesh.timer"
systemctl --user daemon-reload
systemctl --user enable --now rsync-mesh.timer
systemctl --user start rsync-mesh.service
printf 'Installed Tensor direct peer; verify systemctl --user status rsync-mesh.timer\n'
