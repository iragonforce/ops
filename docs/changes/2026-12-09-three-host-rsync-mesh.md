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

## Deletion propagation extension — 2026-12-09

The first production installation completed successfully on Nexus and Tensor. The owner verified all nine file copies (three original test files across three machines). Deletion propagation was subsequently requested.

Source changes:
- `shared/scripts/rsync-mesh-engine.py`: persistent per-host observation snapshots, replicated immutable delete/revive events, safe path validation, deterministic event ordering, recovery archives and deletion-before-data reconciliation.
- `shared/scripts/rsync-mesh-sync.sh`: stable Bash entrypoint to the new Python engine.
- Installers now copy both components and stop the local legacy timer before replacement.
- `shared/tests/test_rsync_mesh_engine.py` tests file deletion, re-creation, folder deletion, folder re-creation, offline peer recovery and direct Tensor–Qubit operation using real local rsync with mocked SSH.
- The shell regression entrypoint executes syntax checks and the integration suite.

Local validation: **five isolated tests passed** in a temporary three-host filesystem simulation. Production deletion-mode upgrade, concurrent-host interactions, SSH-linked file deletion, power-loss recovery and restart persistence are **not verified**. The previous live version did not propagate deletions and remains in service until the owner deploys this change.

Upgrade requirement: stop **both** old timers before installing either new coordinator; rerun tests on both machines; run a successful baseline cycle before attempting deletions. Event history and backup directories must not be discarded. Do not reactivate the old code after deletion events have been created, or stale files may be resurrected.

This remains an rsync-based best-effort polling mesh, not a conflict-free distributed filesystem.

## Live deletion acceptance — 2026-12-09

The owner upgraded both coordinators together after stopping the prior timers. Deployment reported matching Python engine files and enabled/active Nexus system and Tensor user timers. Each service completed successful bidirectional pull/push cycles in its journal. The owner reran the isolated regression suite on both machines: 5/5 passed per host.

**Three-host live acceptance PASS:** disposable file `rsync-delete-test-20261209T194903-3384571.txt` was:
1. Created on Tensor → observed present on Tensor, Nexus and Qubit.
2. Deleted on Qubit → observed absent everywhere.
3. Recreated on Nexus → observed present everywhere.
4. Deleted on Nexus → observed absent everywhere.
5. Recreated on Qubit → observed present everywhere.
6. Deleted on Tensor → observed absent everywhere.

The test required stable presence/absence across repeated checks. This validates all three machines in the normal running topology, not simultaneous conflicting edits or all failure/recovery modes.

Still pending: real folder deletion/recreation, Qubit↔Tensor test with Nexus timer stopped, long-term offline stale-peer recovery, reboot persistence, and live restore of an archived deletion. Keep journal and snapshot directories intact.

## Tensor–Qubit direct-link isolation acceptance — 2026-12-09

The owner temporarily stopped the Nexus systemd timer and service and verified both inactive, then performed live tests over the direct Tensor–Qubit Tailscale connection:

1. Created a disposable file on Tensor → appeared on Qubit (**PASS**).
2. Deleted it on Qubit → deletion propagated to Tensor (**PASS**).
3. Created a disposable file on Qubit → appeared on Tensor (**PASS**).
4. Deleted it on Tensor → deletion propagated to Qubit (**PASS**).

Nexus's synchronization timer and service were restarted by the test's cleanup trap (**PASS**). This validates independent bidirectional replication and deletion between Tensor and Qubit while the Nexus coordinator is stopped; Nexus itself remained reachable for timer control. It does not prove operation during a full Nexus network outage.

Remaining validation: live folder deletion/recreation, prolonged offline-host catch-up, simultaneous conflict behavior, reboot persistence and recovery archives.
