# Directed per-host rsync directories and LAN-first routing

Date: 2026-12-11. Hosts: nexus, tensor, qubit.

## Objective

Replace the legacy all-to-all `~/rsync` root broadcaster with three visible
per-host directories on each machine, while preserving pairwise bidirectional
file deletion and recreation. Optimize for LAN when available, then fall back
to Tailscale without SSH proxy shortcuts.

## Scope

- Added `shared/scripts/rsync-directed-pairs.py` reusing the verified
  `rsync-mesh-engine.py` deletion journal and archive primitives, now scoped
  independently per pair.
- Nexus coordinates Nexus↔Tensor; Qubit launchd coordinates Qubit↔Nexus
  and Qubit↔Tensor. Tensor acts as SSH peer, not a competing coordinator.
- Candidate routes: Qubit→Nexus 192.168.1.2, then 100.96.255.81;
  Qubit→Tensor 192.168.1.3, then 100.114.178.50. Nexus→Tensor uses LAN then
  Tailscale. Qubit's own address candidates 192.168.1.4, 192.168.1.5,
  100.103.67.56 are defined for future peer-ownership changes, but are not
  dialed in the default coordinator topology.
- Added standalone stage-only installers, Nexus systemd units, Qubit launchd
  agent, local regression tests and Ubuntu/macOS CI workflow.
- Only the paired peer folder is read/written. Existing files directly under
  `~/rsync` and the old hidden root-level journals remain untouched.
- Existing SSH keys and host aliases are reused, with explicit IP overrides
  and ProxyCommand/ProxyJump disabled.

## Verification

Source and tests are committed on a **feature branch**. Neither new timer nor
launchd agent has been installed or enabled. The prior production
`rsync-mesh` services remain untouched, as requested until validation.

Test code exercises:
- LAN1→LAN2→Tailscale selection for Qubit;
- Existing LAN addresses for Nexus and Tensor;
- Pair-only propagation, deletions and re-creation;
- Isolation from third hosts and rejection of symlinked local folders.

CI execution and physical tests on macOS/Linux **pending**.

## Safety and cutover constraints

**Stop both legacy timers before starting either new scheduler.** Do not run
two coordinators over a pair. Do not automatically restart the old global
broadcaster after pair-only files exist: it could copy them to all three hosts.
Preserve all legacy and new journals and archives. Simultaneous edits remain
best-effort and may need manual conflict recovery.

## Pending

1. Isolated regression results on Ubuntu and macOS.
2. Qubit noninteractive SSH to Tensor using the existing identity.
3. Verify Qubit→Nexus and Qubit→Tensor direct LAN then Tailscale fallback,
   as well as Nexus→Tensor route order and pair isolation.
4. Stage installers, coordinated cutover, live creation/deletion, offline/reboot
   acceptance, and archive recovery.
5. Only then consider merging the feature branch into `consolidate`.

Runbook: `docs/current/rsync-directed-pairs.md`.
