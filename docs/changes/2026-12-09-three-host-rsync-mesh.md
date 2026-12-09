# Three-host rsync mesh (not deployed)

Date: 2026-12-09. Owners: iragonforce on Nexus, Tensor and Qubit.

## Objective
Provide a non-destructive `~/rsync` exchange folder on all three machines using rsync/SSH, with a direct network link for every pair. Use only direct LAN for Nexus–Tensor and only Tailscale to reach Qubit.

## Source changes
- Nexus source: `shared/scripts/rsync-mesh-sync.sh`, `shared/scripts/install-rsync-mesh-nexus.sh`, and the two systemd system units under `hosts/nexus/files/etc/systemd/system/`.
- Tensor source: same shared script, `shared/scripts/install-rsync-mesh-tensor.sh` and user systemd units under `hosts/tensor/files/home/iragonforce/.config/systemd/user/`.
- Network pairs: Nexus–Tensor direct 192.168.1.2↔192.168.1.3; Nexus–Qubit Tailscale 100.103.67.56; Tensor–Qubit Tailscale 100.103.67.56.
- `docs/current/rsync-mesh.md` is the operator procedure for reusing existing SSH host identities, deploy, checks and rollback.

## Tests
- On isolated test fixtures, the committed shared script passed `bash -n`; the locally verified file had Git blob SHA `75a8a7e99e11e146e22d133a6776796f7fafd3af`, matching the GitHub blob.
- Mocked `ssh`, `rsync`, `ip`, `id` and `hostname` validated Nexus pulls and pushes to two peers (4 rsync invocations), Tensor pulls and pushes to Qubit (2 invocations), and refusal to use an invalid Qubit route (Nexus made only its two Tensor transfers). These are mocked interface tests, not network integration tests.
- Live SSH, Tailscale and LAN routes, timers, login-time behavior, macOS rsync compatibility, direct Tensor–Qubit replication, conflict handling, reboot persistence, and backup retention are **not yet verified**.

## Limits
This is an opportunistic polling mesh, not a transactional distributed filesystem. `--update` favors newer timestamps, `--backup` retains replaced versions, and `--delete` is deliberately absent. Parallel edits and tied mtimes can still cause divergence or losses despite backups. Both coordinators can run concurrently. Do not use for mutable databases, active repositories or frequently co-edited files.

## Rollback
Stop/disable each platform's timer and remove only installed units/scripts, as documented in the operator guide. Retain shared data directories and backup copies. Dedicated SSH keys may be revoked separately. No live configuration was modified by the Git commits.

## Outstanding
Set up folders and peer SSH keys; install and verify each timer on the corresponding host; test all six directions and Nexus-offline Tensor↔Qubit; confirm route enforcement, file versions and reboot persistence. Record results before marking deployment complete.

## SSH identity correction — 2026-12-09

The owner already has host-specific SSH identities configured. Source and installers were updated to use the existing `tensor` and `qubit` SSH aliases rather than demanding `id_ed25519_rsync_mesh` or adding authorized keys. Each connection overrides `HostName` with its required endpoint and sets `ProxyCommand=none` and `ProxyJump=none` to bypass Qubit's convenience proxy that can prefer LAN. Host-specific identity selection and known-host checks remain effective.

Updated tests assert the forced transport and use of aliases. **These updated tests have been committed but must be rerun on Nexus and Tensor before installation.** Live peer authentication, route enforcement, and transfers are still pending.
