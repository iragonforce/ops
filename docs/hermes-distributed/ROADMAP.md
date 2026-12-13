# Distributed Hermes — practical implementation stages

**Operating rule:** [EXECUTION.md](EXECUTION.md) is authoritative. Do the implementation for a stage, run one meaningful outcome check when that stage is ready, commit, update [HANDOFF.md](HANDOFF.md), and continue. Don't run repeated audit/smoke-test gates before implementation. Reserve broader integration, regression and performance evaluation for Stage 6 (with risk-driven exceptions for real high-impact changes). Development may continue across stages without renewed permission; **production changes and GitHub pushes still need explicit user approval**.

| Stage | Feature actually delivered | End-of-stage proof (one focused check) |
| --- | --- | --- |
| 0 — Complete | Three-node audit and Git architecture docs; baseline commit `adbf49b3`. | Published docs. Do not rerun Stage 0. |
| 1 — Qdrant-first assistant | Eligible project questions retrieve from Qdrant first, with relevant provenance, current-state distinction, scoped access and narrow fallback. | One ordinary project question answered from a useful Qdrant hit. |
| 2 — Grafana | Live hardware + model + route + retrieval observability through existing Prometheus/Grafana; fix necessary exporter scrape gaps. | One request appears with correct model/node and retrieval/usage information. |
| 3 — Worker pool | On-demand inference on nexus/tensor and optional qubit, with simple resource admission and fallback. | Two independent workloads execute on suitable nodes without disrupting host use. |
| 4 — Adaptive delegation | Frontier-led plan with decision-model recommendation, policy enforcement and bounded local subagents. | One real low-risk coding task delegated, executed and verified, with appropriate escalation if needed. |
| 5 — Optimization | Small benchmark shortlist and practical model/runtime choices for each GPU/Metal environment. | Chosen settings measurably improve a declared real task without lowering correctness. |
| 6 — Fine-tuning + final check | Curated outcomes and repeatable adapters where sufficient data exists, plus integrated routing/memory/telemetry workflow. | One complete user request goes from ingress through retrieval, delegation, completion and telemetry; run broader integration checks here. |

**Keep complexity proportional.** No lengthy mandatory fixture cohorts, blanket preflight matrices, fault-injection frameworks, duplicated queues/orchestrators or exotic failover. Implement documented user-visible behavior first, with lightweight checks and minimal drift-sensitive inspection.

**Boundary:** Local code edits/tests/commits in approved worktrees are development actions. Git pushes, merges, live deployments/restarts/config updates, destructive actions and Qdrant migrations are production/publishing actions requiring a separate explicit approval. Group approval requests instead of interrupting for each minor file.
