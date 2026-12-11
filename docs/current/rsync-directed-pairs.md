# Directed rsync pairs — staged, NOT deployed

Branch: `feat/rsync-directed-pairs-lan-first` (do not merge or activate until testing on all hosts).
This is a **breaking routing change** from the current three-way broadcast mesh.

## Folder contract

All three hosts have exactly the visible directories `~/rsync/tensor`, `~/rsync/nexus` and `~/rsync/qubit`.

Each non-self-named directory is one half of a **two-way pair**, not a global outbox:

| Source | Partner location | No other destinations |
|---|---|---|
| Tensor `~/rsync/nexus/` | Nexus `~/rsync/tensor/` | Qubit excluded |
| Tensor `~/rsync/qubit/` | Qubit `~/rsync/tensor/` | Nexus excluded |
| Qubit `~/rsync/nexus/` | Nexus `~/rsync/qubit/` | Tensor excluded |

A file added, edited, or deleted on **either side of one pair** is reflected on its partner.
`~/rsync/<this-host>/` remains local-only; no daemon copies it. Existing items at
the *root* of `~/rsync/` are deliberately not migrated, transferred or deleted.

Archives and deletion journal are pair-private hidden subdirectories:
`~/rsync/<peer>/.rsync-mesh-conflicts/` and `~/rsync/<peer>/.rsync-mesh-events/`.
Pair-specific coordinator snapshots live under `~/.local/state/rsync-directed-v2/`.
These must not be deleted. This is an rsync polling service, not a multi-writer database.

## Coordinators and LAN-first failover

Only one coordinator owns each pair. The other side is an SSH/rsync endpoint.
This avoids two independent hosts applying competing delete events:

- **Nexus** owns Nexus↔Tensor.
- **Qubit** owns Qubit↔Nexus and Qubit↔Tensor using a macOS launchd agent.
- **Tensor** provides SSH and rsync, and its **old** mesh timer must be retired at cutover.

| Coordinator dialing peer | Attempt 1 | Attempt 2 | Final fallback |
|---|---|---|---|
| Nexus → Tensor | `192.168.1.3` (LAN) | — | `100.114.178.50` (Tailscale) |
| Qubit → Nexus | `192.168.1.2` (LAN) | — | `100.96.255.81` (Tailscale) |
| Qubit → Tensor | `192.168.1.3` (LAN) | — | `100.114.178.50` (Tailscale) |

Qubit→Nexus transfers are initiated by Qubit over the direct LAN to `192.168.1.2`, falling back to the Nexus Tailscale IP `100.96.255.81` when LAN cannot be reached. Nexus→Qubit files are pulled by Qubit through that same pair connection.

Address corrections: requested `192.192.168.5` interpreted as Qubit's known
`192.168.1.5`; requested `192.168.2` interpreted as Nexus's known
`192.168.1.2`. Verify IP assignments before deployment.

The system selects a direct LAN candidate only if the OS route is non-Tailscale
and SSH authentication succeeds without a password or interactive agent. Each SSH
connection bypasses any ProxyCommand/ProxyJump, but preserves the host-specific
SSH key and known-host configuration. A failed candidate moves to the next address;
a mid-transfer error retries another address in the same cycle, without updating
the pair observation snapshot until both directions finish.

## Preflight before stopping anything

1. Ensure Qubit has Python 3.9+ and rsync, and that its existing SSH identities
   authenticate to both Nexus and Tensor without interaction: `ssh -o HostName=192.168.1.3 -o ProxyCommand=none -o ProxyJump=none -o BatchMode=yes tensor true`.
2. On Nexus, verify SSH to Tensor at its LAN/Tailscale candidates. On Qubit, verify SSH to both Nexus and Tensor, including the fallback Tailscale addresses.
   Confirm `ssh -G` selects existing identities, and verify any new host-key fingerprints independently.
3. Fetch this feature branch into **separate** `~/ops-rsync-directed` Git worktrees on all
   three hosts. Do not update your running `~/ops-rsync-mesh` worktrees.
4. Run `python3 -B ~/ops-rsync-directed/shared/tests/test_rsync_directed_pairs.py -q`
   on both Linux hosts and Qubit. This runs isolated pair operations with local
   rsync and mocks SSH; it does **not** validate production networking.
5. Stage, but do not activate, the new scripts:
   - Nexus: `OPS_REPO=~/ops-rsync-directed bash ~/ops-rsync-directed/shared/scripts/stage-rsync-directed-nexus.sh`.
   - Tensor: `bash ~/ops-rsync-directed/shared/scripts/stage-rsync-directed-tensor.sh`.
   - Qubit: `OPS_REPO=~/ops-rsync-directed bash ~/ops-rsync-directed/shared/scripts/stage-rsync-directed-qubit.sh`.
   Before staging, inspect the three host directories for preexisting data.

## Coordinated activation — DO NOT RUN BEFORE PREFLIGHT

Stop and verify **both** legacy timers (Tensor user and Nexus system). This must
happen **before starting either new coordinator**, otherwise the legacy broadcaster
can send pair-only files to the wrong machine.

On Tensor:
`systemctl --user disable --now rsync-mesh.timer; systemctl --user stop rsync-mesh.service`.

On Nexus:
`sudo systemctl disable --now rsync-mesh.timer; sudo systemctl stop rsync-mesh.service`.

Then start **Nexus's new system timer**:
`sudo systemctl enable --now rsync-directed.timer; sudo systemctl start rsync-directed.service`.

On **Qubit**, in its logged-in graphical session:
`launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.blinkwired.rsync-directed.plist`
and `launchctl kickstart gui/$(id -u)/com.blinkwired.rsync-directed`.
Inspect `launchctl print gui/$(id -u)/com.blinkwired.rsync-directed` and
`~/Library/Logs/rsync-directed{,.error}.log`.

Do not automatically restart the old broadcaster as rollback after directed
files or tombstones exist; it could spread or resurrect files across all hosts.
If a new coordinator fails, stop both new schedulers while preserving all data,
journals and archives; inspect/reconcile before changing routing again.

## Acceptance and outstanding

- Six directions of **pair-only** file creation; confirm third machine never gets file.
- Each pair's deletion and recreation in both directions, with archived old copies.
- Nexus coordinator inactive: Tensor↔Qubit direct synchronization continues (Qubit owns that pair).
- All advertised LAN IPs unavailable: Tailscale gets selected.
- Qubit moving between Wi-Fi/Ethernet networks: route choice recovers.
- Reboot persistence for systemd and macOS launchd.
- Prolonged-offline/reconnect and simultaneous edits remain best-effort; don't
  use for live databases or files edited concurrently on multiple hosts.

**Status:** Source staged in feature branch only. Legacy live v1 continues unchanged.
