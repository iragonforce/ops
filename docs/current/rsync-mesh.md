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
ssh -o HostName=192.168.1.3 -o ProxyCommand=none -o ProxyJump=none tensor 'mkdir -p "$HOME/rsync/.rsync-mesh-conflicts"'
ssh -o HostName=100.103.67.56 -o ProxyCommand=none -o ProxyJump=none qubit 'mkdir -p "$HOME/rsync/.rsync-mesh-conflicts"'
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

## Step 2: verify the existing SSH identities (no new keys)

Use the identities already configured for the `Host tensor` and `Host qubit` aliases in each Linux machine's `~/.ssh/config`. The mesh explicitly overrides the **destination address** and disables `ProxyCommand` / `ProxyJump` while preserving each alias's existing `IdentityFile`, `UserKnownHostsFile`, and `HostKeyAlias`.

This is essential because Qubit's existing convenience `ProxyCommand` can choose `192.168.1.4`, `192.168.1.5`, or `100.103.67.56`. The mesh must **never** fall back to LAN for Qubit.

On **Nexus**, check the identities that SSH will select:

```bash
ssh -G -o HostName=192.168.1.3 -o ProxyCommand=none -o ProxyJump=none tensor | grep -Ei '^(hostname|identityfile|hostkeyalias|proxycommand|proxyjump) '
ssh -G -o HostName=100.103.67.56 -o ProxyCommand=none -o ProxyJump=none qubit | grep -Ei '^(hostname|identityfile|hostkeyalias|proxycommand|proxyjump) '
```

On **Tensor**, check the direct Qubit identity:

```bash
ssh -G -o HostName=100.103.67.56 -o ProxyCommand=none -o ProxyJump=none qubit | grep -Ei '^(hostname|identityfile|hostkeyalias|proxycommand|proxyjump) '
```

These commands show key **paths**, not private key contents. Confirm the selected existing identities are authorized on the destination.

Before installing, test authentication **without the interactive SSH agent** (as will be required for systemd):

```bash
# Nexus:
env -u SSH_AUTH_SOCK -u SSH_ASKPASS ssh -o HostName=192.168.1.3 -o ProxyCommand=none -o ProxyJump=none -o BatchMode=yes tensor true
env -u SSH_AUTH_SOCK -u SSH_ASKPASS ssh -o HostName=100.103.67.56 -o ProxyCommand=none -o ProxyJump=none -o BatchMode=yes qubit true

# Tensor:
env -u SSH_AUTH_SOCK -u SSH_ASKPASS ssh -o HostName=100.103.67.56 -o ProxyCommand=none -o ProxyJump=none -o BatchMode=yes qubit true
```

If these fail but an interactive SSH session works, the existing key may rely on an agent. Configure an unattended authorized identity or a reliable agent socket before enabling the timers; the installers fail closed when agentless authentication is unavailable. If SSH reports an unknown host key, verify the fingerprint against the target machine before adding it to known_hosts. Existing key files and SSH configuration are otherwise unchanged. No `ssh-keygen` or `ssh-copy-id` is required when the existing keys already authenticate without prompting.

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

Nexus uses a **system** `rsync-mesh.timer`. Tensor uses a **user** `rsync-mesh.timer`, plus lingering so the user service can run when not logged in. The script checks routing on each cycle, pins SSH to each prescribed IP address, and disables the existing SSH proxy fallback. It refuses to use nonconforming interfaces. Both timers recheck five seconds after each completed service run, subject to service execution time.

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

## Deletion propagation upgrade (2026-12-09)

The deletion-aware implementation is in `shared/scripts/rsync-mesh-engine.py`, invoked through the existing `rsync-mesh-sync.sh` entrypoint. Both Linux hosts need the **same revision** before their timers resume. Never add bare `--delete` to a bidirectional rsync command.

1. On **both** Nexus and Tensor, fetch `consolidate` and update their detached `~/ops-rsync-mesh` worktrees. Run `bash ~/ops-rsync-mesh/shared/tests/test_rsync_mesh.sh` on each. It checks real local rsync operations in isolated test directories, but does **not** test the production SSH links.
2. Stop **both** old timers/services before installing either replacement. From Tensor, stop the Tensor user timer with `systemctl --user stop rsync-mesh.timer rsync-mesh.service`; on Nexus run `sudo systemctl stop rsync-mesh.timer rsync-mesh.service`. Keep both stopped while the upgrade is in progress.
3. Deploy both scripts and the Python engine with the existing installers, `OPS_REPO=~/ops-rsync-mesh bash ~/ops-rsync-mesh/shared/scripts/install-rsync-mesh-{nexus,tensor}.sh` on their respective hosts. These installers stop their local service before copying the new engine and wrapper and enable it after installation.
4. Let both coordinators complete at least one successful sync **before testing deletion**. This creates the baseline per-host inventories under `~/.local/state/rsync-mesh`.
5. Test with a uniquely named disposable file and folder. Verify file deletion and folder deletion on each host propagate to both others, and that re-creating a deleted filename propagates again. Repeat Tensor↔Qubit with Nexus's timer temporarily stopped; check `journalctl` for journal errors.

### How deletion works

- Each coordinator records per-host observations and an immutable file/folder event journal under `~/rsync/.rsync-mesh-events/`, replicated across all reachable hosts using rsync.
- The journal carries **deletions and recreations**. Rejoining peers retrieve it before data transfer, so stale offline copies cannot silently resurrect previously deleted data.
- When a deletion is observed, each available copy is **moved** (not unlinked) into its host's `~/rsync/.rsync-mesh-conflicts/deleted/<event-id>/...` as a recovery archive. These archives and the journal are excluded from regular data transfers.
- Journal and snapshot history must be retained. Do **not** manually remove `.rsync-mesh-events` or `~/.local/state/rsync-mesh`; doing so can break deletion detection or cause stale file resurrection.
- An initial successful observation is required: items deleted before a host's first deletion-aware inventory may not be recognized as deletions.
- This is a best-effort polling mesh. Concurrent updates, deletes and recreations on different machines can still conflict, even with deterministic event ordering and archives. Do not use this for databases or actively shared mutable repositories.
- Archives and append-only event files accumulate; do not automate pruning until a documented retention policy and offline-host acknowledgments are implemented.
- Upgrading only one coordinator while the old version runs on the other can cause file resurrection. Never mix versions during activation.

### Safety limits

- File and directory deletion now propagates, after the initial deletion-aware baseline has been captured. There is **no** global `--delete` flag; deletion events explicitly identify affected paths.
- `--update`: newer destination files are not overwritten by older ones. Replaced versions and deletion archives are saved under the receiving host's hidden `~/rsync/.rsync-mesh-conflicts/` directory. Backups accumulate and require separate periodic review.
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

Keep the three `~/rsync` folders, conflict backups, replicated event journals and per-coordinator observation snapshots. Do not reactivate the old rsync script without reviewing journaled deletions, because it could resurrect stale copies. The existing SSH identities remain untouched. Do not disable lingering if other user services depend on it.

## Verification status

- Repo source and deployment guides: committed to `consolidate`.
- Original (no-deletion) version: physical installation and all nine file copies were verified by the owner on 2026-12-09.
- Deletion-aware revision: **deployed** on Nexus (systemd system timer) and Tensor (systemd user timer). Both active/enabled; installed Python engines compared equal to the committed sources. Five isolated regression tests passed on each host.
- **Live acceptance on 2026-12-09:** a uniquely named disposable file was created on Tensor, deleted from Qubit, recreated on Nexus, deleted from Nexus, recreated on Qubit, and deleted from Tensor. All six transitions converged on all three hosts, with three copies present or absent as expected. The final test file was absent on all hosts. The user supplied the successful output.
- **Direct Tensor↔Qubit isolation acceptance on 2026-12-09: PASS.** The Nexus systemd timer/service were stopped and verified inactive. Tensor-created file appeared on Qubit; Qubit deletion propagated to Tensor; Qubit-created file appeared on Tensor; Tensor deletion propagated to Qubit. All four checks passed. Nexus's synchronization timer and service were restarted successfully afterward.
- **Remaining checks:** test folder deletion and recreation live; confirm offline recovery after a prolonged disconnect, conflicting simultaneous edits, reboot persistence and archive restoration.
