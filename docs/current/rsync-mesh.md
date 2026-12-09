# Three-host rsync mesh — deployment pending

Owner: `iragonforce`. Coordinator: **nexus** (Debian). Shared folder: `~/rsync`.

| Host | Folder | Transport from Nexus |
|---|---|---|
| Nexus | `/home/iragonforce/rsync` | Coordinator |
| Tensor | `/home/iragonforce/rsync` | LAN SSH to `192.168.1.3` from `192.168.1.2` |
| Qubit | `/Users/iragonforce/rsync` | Tailscale SSH to `100.103.67.56` via `tailscale0` |

The Nexus systemd timer pulls from each reachable host, then pushes to each whose pull succeeded. A new cycle starts approximately five seconds after the previous finishes. No agent or background rsync daemon is installed on Tensor or Qubit.

## Bootstrap on Nexus (as iragonforce)

1. Pull source, create the three folders. SSH access to both peers must already work (enable macOS Remote Login if necessary):

   ```bash
   git -C "$HOME/ops" pull --ff-only
   mkdir -p "$HOME/rsync/.rsync-mesh-conflicts"
   ssh iragonforce@192.168.1.3 'mkdir -p "$HOME/rsync/.rsync-mesh-conflicts"'
   ssh iragonforce@100.103.67.56 'mkdir -p "$HOME/rsync/.rsync-mesh-conflicts"'
   ```

2. Generate a **dedicated unattended SSH key** on Nexus and authorize it on both peers. Authentication prompts may appear; verify the SSH host-key fingerprints before accepting first connections. **Never commit the private or public key into ops.**

   ```bash
   install -d -m 700 "$HOME/.ssh"
   test -f "$HOME/.ssh/id_ed25519_rsync_mesh" || ssh-keygen -t ed25519 -N '' -f "$HOME/.ssh/id_ed25519_rsync_mesh" -C nexus-rsync-mesh
   ssh-copy-id -i "$HOME/.ssh/id_ed25519_rsync_mesh.pub" iragonforce@192.168.1.3
   ssh-copy-id -i "$HOME/.ssh/id_ed25519_rsync_mesh.pub" iragonforce@100.103.67.56
   ```

3. Preview and install the timer:

   ```bash
   bash "$HOME/ops/shared/scripts/rsync-mesh-sync.sh" --dry-run
   bash "$HOME/ops/shared/scripts/install-rsync-mesh-nexus.sh"
   ```

4. Test with one uniquely named file dropped in each machine's `~/rsync`, confirm that each appears on the other two, then inspect:

   ```bash
   systemctl status rsync-mesh.timer
   journalctl -u rsync-mesh.service -n 60 --no-pager
   ```

## Semantics and safeguards

- **No deletion propagation:** deleting a file on one machine is not a way to delete it everywhere; another copy can bring it back.
- **Newest mtime generally wins:** rsync `--update` avoids overwriting a newer destination. When an existing destination file is replaced, its older version is backed up under `~/rsync/.rsync-mesh-conflicts/` on that machine. That folder is excluded from transfer.
- **Conflicts:** simultaneous edits, unsynchronized system clocks, and different contents with identical size/mtime may not converge as expected. This is suited for drop-folder transfer, not conflict-free collaboration. Use the existing Syncthing deployment if automatic deletion propagation or robust conflict tracking is required.
- **In-progress writes:** the service may copy a file while it is being written. For large files, write outside `~/rsync` and move the finished file into it.
- **Network isolation:** Tensor's SSH connection is refused by the script unless the route is direct LAN with Nexus source `192.168.1.2`. Qubit requires `tailscale0`. Routes are checked on every cycle.
- **Offline hosts:** unreachable peers are skipped; next timer cycle retries. The script uses SSH BatchMode and strict host-key verification.
- **Secrets:** never put secrets in `~/rsync`. The unattended SSH private key resides only on Nexus at `~/.ssh/id_ed25519_rsync_mesh`.

## Rollback

On Nexus:

```bash
sudo systemctl disable --now rsync-mesh.timer
sudo systemctl stop rsync-mesh.service
sudo rm -f /etc/systemd/system/rsync-mesh.{service,timer} /usr/local/libexec/rsync-mesh-sync
sudo systemctl daemon-reload
```

This intentionally retains the three `~/rsync` directories and conflict backups. Revoke the dedicated public key on peers if decommissioning permanently.

## Verification status

- Bash syntax, systemd unit syntax, and mocked two-pull/two-push ordering: **passed locally**.
- Real-machine SSH authorization, LAN/Tailscale routing, reboot persistence, bidirectional transfers, backup retention and throughput: **pending physical verification**.
