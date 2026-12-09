# Three-machine rsync mesh — deployment pending

Owner: `iragonforce`. All three machines share `~/rsync`. **All three pairs sync bidirectionally** using SSH/rsync, without a separate daemon or any public ports.

| Pair | Coordinator | Remote SSH address | Transport |
|---|---|---|---|
| Nexus ↔ Tensor | Nexus | `192.168.1.3` | Direct LAN, source `192.168.1.2` |
| Nexus ↔ Qubit | Nexus | `100.103.67.56` | Tailscale only |
| Tensor ↔ Qubit | Tensor | `100.103.67.56` | Tailscale only |

Paths: Nexus and Tensor `/home/iragonforce/rsync`; Qubit `/Users/iragonforce/rsync`. Both Linux hosts coordinate the links shown above. Qubit only needs SSH access and the bundled macOS `rsync`, not a polling service. A file on any one machine reaches both others, even when Nexus is temporarily offline **provided Tensor and Qubit are online**. When Nexus comes back, it catches up through the two remaining connections.

## Step 1: prepare folders and pull ops

On **Nexus** (as iragonforce), fetch the configuration without touching the active worktree:

```bash
git -C "$HOME/ops" fetch origin consolidate
if [[ -d "$HOME/ops-rsync-mesh" ]]; then
  git -C "$HOME/ops-rsync-mesh" checkout --detach origin/consolidate
else
  git -C "$HOME/ops" worktree add --detach "$HOME/ops-rsync-mesh" origin/consolidate
fi
mkdir -p "$HOME/rsync/.rsync-mesh-conflicts"
ssh iragonforce@192.168.1.3 'mkdir -p "$HOME/rsync/.rsync-mesh-conflicts"'
ssh iragonforce@100.103.67.56 'mkdir -p "$HOME/rsync/.rsync-mesh-conflicts"'
```

On **Tensor** (as iragonforce), do the same:

```bash
git -C "$HOME/ops" fetch origin consolidate
if [[ -d "$HOME/ops-rsync-mesh" ]]; then
  git -C "$HOME/ops-rsync-mesh" checkout --detach origin/consolidate
else
  git -C "$HOME/ops" worktree add --detach "$HOME/ops-rsync-mesh" origin/consolidate
fi
mkdir -p "$HOME/rsync/.rsync-mesh-conflicts"
```

On Qubit, verify that **System Settings → General → Sharing → Remote Login** permits the `iragonforce` account. Verify `rsync --version` locally. If SSH host keys are unknown, validate the reported fingerprints independently before accepting.

The isolated `~/ops-rsync-mesh` worktree is for installation only. Do not store shared transfer data there; it remains in `~/rsync`.

## Step 2: authorize two dedicated SSH keys

On **Nexus**, create a dedicated key and authorize it on **both Tensor and Qubit**:

```bash
install -d -m 700 "$HOME/.ssh"
test -f "$HOME/.ssh/id_ed25519_rsync_mesh" || ssh-keygen -t ed25519 -N '' -f "$HOME/.ssh/id_ed25519_rsync_mesh" -C nexus-rsync-mesh
ssh-copy-id -i "$HOME/.ssh/id_ed25519_rsync_mesh.pub" iragonforce@192.168.1.3
ssh-copy-id -i "$HOME/.ssh/id_ed25519_rsync_mesh.pub" iragonforce@100.103.67.56
```

On **Tensor**, create a separate key and authorize it on **Qubit**:

```bash
install -d -m 700 "$HOME/.ssh"
test -f "$HOME/.ssh/id_ed25519_rsync_mesh" || ssh-keygen -t ed25519 -N '' -f "$HOME/.ssh/id_ed25519_rsync_mesh" -C tensor-rsync-mesh
ssh-copy-id -i "$HOME/.ssh/id_ed25519_rsync_mesh.pub" iragonforce@100.103.67.56
```

Use existing SSH authentication to authorize the keys. If `ssh-copy-id` is unavailable on a host, append its `*.pub` contents manually to the destination's `~/.ssh/authorized_keys` with directory permission `700` and file permission `600`. Never put private keys, authentication information, or the synced files in Git.

## Step 3: inspect planned changes, then install

On **Nexus**:

```bash
bash "$HOME/ops-rsync-mesh/shared/scripts/rsync-mesh-sync.sh" --dry-run
OPS_REPO="$HOME/ops-rsync-mesh" bash "$HOME/ops-rsync-mesh/shared/scripts/install-rsync-mesh-nexus.sh"
```

On **Tensor**:

```bash
bash "$HOME/ops-rsync-mesh/shared/scripts/rsync-mesh-sync.sh" --dry-run
OPS_REPO="$HOME/ops-rsync-mesh" bash "$HOME/ops-rsync-mesh/shared/scripts/install-rsync-mesh-tensor.sh"
sudo loginctl enable-linger iragonforce
```

Nexus uses a **system** `rsync-mesh.timer`. Tensor uses a **user** `rsync-mesh.timer`, plus lingering so the user service can run when not logged in. The script checks routing on each cycle and refuses to use nonconforming interfaces. Both timers recheck five seconds after each completed service run, subject to service execution time.

## Step 4: verify each leg

1. Create three unique filenames, one in each local `~/rsync`.
2. Wait for both timers to run and verify that **each file exists on all three hosts**, including Tensor ↔ Qubit when Nexus's timer is stopped.
3. Inspect services:

```bash
# Nexus:
systemctl status rsync-mesh.timer
journalctl -u rsync-mesh.service -n 60 --no-pager

# Tensor:
systemctl --user status rsync-mesh.timer
journalctl --user -u rsync-mesh.service -n 60 --no-pager
```

### Safety limits

- No `--delete`: deleting or renaming a file on one host does not remove it elsewhere. Old names can reappear from another host.
- `--update`: newer destination files are not overwritten by older ones. Replaced versions are saved under the receiving host's hidden `~/rsync/.rsync-mesh-conflicts/` directory, excluded from syncing. Backups accumulate and require separate periodic review.
- Rsync is **not conflict-free three-way merge**: equal timestamps with different content and simultaneous modifications can cause unexpected choices. Backups reduce loss risk, but do not guarantee recovery of every racing write. Use unique file names for transfers.
- For very large or long-running writes, write the file outside `~/rsync`, then move it into the folder only when complete.
- Tailscale and normal SSH must already be working, and `rsync` must be available on all three hosts. No firewall rule opens new public SSH access.
- Tensor/Nexus transport enforcement is performed by `ip route get`: direct LAN to Tensor, `tailscale0` to Qubit. Network topology may need revalidation if addresses or interfaces change.

### Rollback (preserves data)

On Nexus:

```bash
sudo systemctl disable --now rsync-mesh.timer
sudo systemctl stop rsync-mesh.service
sudo rm -f /etc/systemd/system/rsync-mesh.{service,timer} /usr/local/libexec/rsync-mesh-sync
sudo systemctl daemon-reload
```

On Tensor:

```bash
systemctl --user disable --now rsync-mesh.timer
systemctl --user stop rsync-mesh.service
rm -f "$HOME/.config/systemd/user/rsync-mesh."{service,timer} "$HOME/.local/bin/rsync-mesh-sync"
systemctl --user daemon-reload
```

Keep the three `~/rsync` folders and conflict backups. Revoke the dedicated public keys from the SSH servers for permanent retirement. Do not disable lingering if other user services depend on it.

## Verification status

- Repo source and deployment guides: committed to `consolidate`.
- Physical installation, network route checks, key authentication, conflict behavior, reboot persistence and real replication: **not verified on hosts**.
- Do not mark this live until the six directional transfers and a Nexus-offline Tensor↔Qubit test pass.
