#!/usr/bin/env bash
# Deploy the Nexus coordinator without modifying SSH keys or remote hosts.
set -euo pipefail

if [[ $(id -un) != iragonforce || $(hostname -s) != nexus ]]; then
  printf 'Run this as iragonforce on nexus.\n' >&2
  exit 2
fi

repo="${OPS_REPO:-$HOME/ops}"
[[ -f "$repo/shared/scripts/rsync-mesh-sync.sh" ]] || {
  printf 'Missing source at %s; pull ops first.\n' "$repo" >&2
  exit 1
}
# SSH identities are loaded from existing Host aliases in ~/.ssh/config.
# Preflight ignores SSH_AUTH_SOCK because the unattended systemd service
# cannot assume an interactive agent is available.

mkdir -p "$HOME/rsync/.rsync-mesh-conflicts"
# Reject installation if existing SSH identities cannot connect over their
# mandated links (Qubit via Tailscale, Tensor via direct LAN).
for entry in "tensor 192.168.1.3" "qubit 100.103.67.56"; do
  read -r peer addr <<< "$entry"
  if ! env -u SSH_AUTH_SOCK -u SSH_ASKPASS ssh -o "HostName=$addr" -o ProxyCommand=none -o ProxyJump=none \
       -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=5 \
       "iragonforce@$peer" \
       'mkdir -p "$HOME/rsync/.rsync-mesh-conflicts" && command -v rsync >/dev/null && test -w "$HOME/rsync"'; then
    printf 'SSH preflight failed: %s (%s)\n' "$peer" "$addr" >&2
    exit 1
  fi
done

# Prevent an older timer run from reintroducing deleted files during upgrade.
sudo systemctl stop rsync-mesh.timer || true
sudo systemctl stop rsync-mesh.service || true
sudo install -D -m 0755 "$repo/shared/scripts/rsync-mesh-engine.py" \
  /usr/local/libexec/rsync-mesh-engine.py
sudo install -D -m 0755 "$repo/shared/scripts/rsync-mesh-sync.sh" \
  /usr/local/libexec/rsync-mesh-sync
sudo install -D -m 0644 \
  "$repo/hosts/nexus/files/etc/systemd/system/rsync-mesh.service" \
  /etc/systemd/system/rsync-mesh.service
sudo install -D -m 0644 \
  "$repo/hosts/nexus/files/etc/systemd/system/rsync-mesh.timer" \
  /etc/systemd/system/rsync-mesh.timer
sudo systemctl daemon-reload
sudo systemctl enable --now rsync-mesh.timer
sudo systemctl start rsync-mesh.service
printf 'Installed. Check: systemctl status rsync-mesh.timer; journalctl -u rsync-mesh.service -n 50\n'
