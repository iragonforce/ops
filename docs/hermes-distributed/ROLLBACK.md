# Rollback and recovery boundaries

## Stage 0 (current)

No runtime rollback: no install, deployment, service restart, model/config/collection change, external message or push was performed. The only deliverable is local Git documentation. To undo it while preserving history, confirm the displayed branch is `docs/hermes-distributed-stage0`, check the worktree is clean and confirm `HEAD` is the documentation commit identified in the Stage 0 report. From the dedicated worktree, run:

```sh
cd /opt/data/workspace/worktrees/ops/hermes-distributed-stage0
git status --short --branch
git show --stat --oneline HEAD
# Only if HEAD is the unchanged Stage 0 docs commit and there are no edits:
git revert --no-edit HEAD
```

The production checkouts do not enter this procedure. `git revert` was not executed; verify on use that the new commit reverts only the Stage 0 files. Keep the local branch for provenance unless the owner asks to remove it.

## Recovery design for later stages (proposed; not exercised)

| Boundary | Targeted rollback and check |
| --- | --- |
| Retrieve/policy | Pin the old adapter + policy version and affected profile; roll back only the new policy/config and affected connection if separately authorized. Verify one known allowed and one denied project lookup and normal CLI; never restore collection data for an adapter problem. Existing CPU fallback instructions are in `../changes/2026-12-07-nexus-qdrant-query-fallback.md:66-70`; Stage 1 should preserve that service. |
| Metrics | Revert only new scrape/exporter/dashboard provisioning. Confirm prior scrapes and alerts, absence of sensitive labels, and unaffected inference/health. Leave telemetry retention untouched unless explicitly approved. |
| Worker | Disable only the faulty route; do not touch existing Nexus/Tensor credentials or GPU-wide scheduling. Reconcile admitted receipts, leases and cleanup before revoking any worker route; restore previous pinned worker config with an approved operation. Check safe fallback and ownership. Qubit remains skipped when unavailable. |
| Models and embeddings | Restore previous digest/backend/context and verify capability and memory floor. Shadow index changes use alias/router rollback to the previous verified target, preserving both collections and writer state. Never mix vectors blindly or delete a collection to recover a route. |
| Nexus outage | Owner may manually start the existing standalone client profile on an accessible node with its own credentials and permitted data; no assumed single sign-on, Qdrant access or automatic production failover. Verify current target model/provider before use. |

Before any live change identify the exact owning Git revision and effective running fingerprint, prove backup/snapshot readability and crash-consistency strategy, name every affected host/service/path and owner-approved window, and stage an executable rollback for the version actually running. `inventory/backups.md` describes existing protected Hermes archives and ZFS recovery; Qdrant previous migration recovery is in `../current/hermes-qdrant-memory.md` and `../backups/qdrant-memory-v2-20261122-113449/README.md`. These are references, not instructions to restore systems during Stage 0. Git does not back up OAuth, SQLite state or Qdrant. Never publish credentials or synchronize live session stores.
