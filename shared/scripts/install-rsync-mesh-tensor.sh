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
[[ -r "$HOME/.ssh/id_ed25519_rsync_mesh" ]] || {
  printf 'Missing dedicated SSH key; see docs/current/rsync-mesh.md\n' >&2
  exit 1
}

mkdir -p "$HOME/rsync/.rsync-mesh-conflicts"
if ! ssh -i "$HOME/.ssh/id_ed25519_rsync_mesh" \
    -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=5 \
    iragonforce@100.103.67.56 \
    'test -d "$HOME/rsync/.rsync-mesh-conflicts" && command -v rsync >/dev/null'; then
  printf 'Qubit remote prerequisite check failed.\n' >&2
  exit 1
fi

# User units do not require root. Enable lingering for headless boot operation
# separately (sudo loginctl enable-linger iragonforce).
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
