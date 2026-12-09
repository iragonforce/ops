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
[[ -r "$HOME/.ssh/id_ed25519_rsync_mesh" ]] || {
  printf 'Missing SSH key; complete bootstrap in docs/current/rsync-mesh.md.\n' >&2
  exit 1
}

mkdir -p "$HOME/rsync/.rsync-mesh-conflicts"
# Fail before enabling a timer if the key cannot authenticate to either host.
for target in 192.168.1.3 100.103.67.56; do
  if ! ssh -i "$HOME/.ssh/id_ed25519_rsync_mesh" -o BatchMode=yes \
       -o StrictHostKeyChecking=yes -o ConnectTimeout=5 \
       "iragonforce@$target" true; then
    printf 'SSH preflight failed: %s\n' "$target" >&2
    exit 1
  fi
done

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
