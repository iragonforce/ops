# Handoff — Distributed Hermes Stage 0

- **Status:** Planning/audit deliverable complete; runtime audit coverage partial. No production validation is substituted for the read-only checks. Do not treat any later stage as authorized.
- **Scope:** Nexus as authoritative control plane; Codex planning; constrained local workers; project-scoped knowledge first; one stage per chat; no installs, config/runtime changes, writes to Qdrant, pushes, restarts, heavy model loads or deployments in Stage 0.
- **Git:** `iragonforce/ops`, local branch `docs/hermes-distributed-stage0` in `/opt/data/workspace/worktrees/ops/hermes-distributed-stage0`, based on independently verified remote `consolidate` commit `baac6a5357022b7a047379c0a1f7872cc3ad4fba`. The exact Stage 0 SHA is in the delivered next-chat prompt; `git log -1 --format=%H -- docs/hermes-distributed/HANDOFF.md` on the task branch also identifies this committed record. A file cannot embed the hash of its own commit. Nothing was pushed; TUI sessions need access to this repository/worktree, not the last conversation.
- **Deployment:** No node changed. Only readbacks, existing-tool retrieval and a local documentation commit. No local-intelligence findings accepted: the receipt remained pending on its one permitted recovery; independent host/Git evidence replaced it. No ingestion or indexing initiated.

## What is verified

- Nexus management route, Tensor Desktop terminal, and Tensor-to-Qubit strict-key SSH reached the intended hosts. Local Hermes exists on all three. Nexus gateway and existing analyst-worker handoff are active; Tensor has CUDA discovery, an inactive managed llama.cpp unit and separate active Ollama; Qubit has active Hermes but no observed serving worker. See [Baseline](BASELINE.md).
- Nexus `qdrant_memory` is green/dense and its live MCP adapter matches the Git SHA-256. The single broad current-mode MCP result was sourced but insufficient. CPU fallback settings and models match documented roles; historical fallback validation was not repeated.
- Prometheus returned five configured jobs. Tensor and Qubit node exporter scrapes were down although their hosts were reachable. Existing Grafana/Prometheus should be reused, not duplicated.

## Gaps and next safe action

Nexus Hermes runtime is newer than the tracked Compose definition; reconcile ownership before touching it. No fresh per-interface delivery, authorization matrix, actual Vulkan/Metal model offload, exact production CUDA residency/throughput, cold failover/load, live exporter repair, backup restore or active decision route was validated. Stage 1 does not depend on load testing or repairing other interfaces; record those gates for their owning stages. See [architecture](ARCHITECTURE.md), [roadmap](ROADMAP.md), [benchmarks](BENCHMARKS.md), [decisions](DECISIONS.md) and [rollback](ROLLBACK.md).

Fresh chat, before Stage 1:

1. Verify the intended worktree branch and full pinned handoff SHA. Read this file and the architecture, baseline, roadmap, benchmarks and rollback. If the ref is missing, do not approximate it with a remote or different checkout.
2. Repeat the narrow read-only checks that matter for Stage 1: Nexus host and running Hermes identity/config plus live `qdrant_memory` readiness/shape, existing adapter source hash and Qdrant availability in that fresh session. If resource and authorization constraints allow an ordinary bounded search without a heavy or additional persistent load, run one Qdrant-first known-positive lookup (the CraftControl timer `Persistent=true` from the dated fallback record); validate its path, revision and returned passage, and distinguish current Git from live state. Another incomplete snippet or unreachable route is not a pass. If the query would violate the load boundary, say so and stop pending approval for an appropriately bounded test.
3. Compare observations with baseline and report drift. If critical functionality is missing, stop and request permission for the specific repair or rollback. Do not silently edit production. Only after the owner explicitly authorizes **Stage 1 development** in that chat, implement the scoped fixed retrieval/provenance/access/fallback pilot. Still request separate approval for any push, deployment or runtime change. Stop at the end of Stage 1 and prepare its fresh-session gate.
