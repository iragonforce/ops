# Implementation stages and acceptance gates

One stage per chat. Only Stage 0 (read-only audit and local planning commit) is authorized as of 2026-12-13. Targets below are proposed, not measured pass results. Neither stage authorization nor a green synthetic test is deployment authorization.

```text
0 audit + pinned handoff
  -> 1 Qdrant-first pilot, provenance and authorization
       -> 2 observability and instrumentation contract
            -> 3 restricted workers, admission and fallback
                 -> 4 measured adaptive delegation and approval gates
                      -> 5 paired optimization and candidate selection
                           -> 6 opt-in learning, evaluation and controlled rollout
```

The Stage 3 worker registry depends on Stage 2 health/telemetry and current Tensor admission; Stage 4 consumes registry capabilities, paired route metrics and Stage 1 context protection. Lightweight benchmark fixtures can precede a deployment, but cross-node load experiments require Stage 3 worker controls and their own approval. Any ingress retains its existing behavior until tested and approved.

| Stage | Dependencies / minimum implementation | Proposed acceptance |
| --- | --- | --- |
| 0 — Audit | Read-only host/route, version, artifact, socket, config, projects, Qdrant and telemetry evidence; identify inaccessible, noninvasive checks deferred, drift and risks. | All reachable hosts identified from safe routes; model inventory separates installed/configured/running; existing Qdrant read and telemetry sampled; seven docs in one pinned clean local commit; no production modification. Current functional gaps explicitly named, not promoted to passes. |
| 1 — Qdrant-first general assistant | Prioritize existing Nexus adapter and current source filters. Use pinned questions, actor/project permission matrix and fallback tests with offline fixture failures first. No new model or collection by default. | In fresh Nexus sessions: Qdrant search is the first evidence tool on 100% of eligible project-first fixtures; ≥90% expected authoritative source appears in top 3 on answerable cases; ≥90% answers scored correct; zero material unsupported claims, scope leaks or unauthorized write actions. ≥90% of sufficient-hit cases need no host commands; every stale/down/denied case is labeled and follows allowed fallback. Record p50/p95; MCP no attempt beyond configured total deadline + 0.5 s measurement tolerance. Verify read-only scope at the enforcement point, not with prompting. |
| 2 — Observability | Reuse Grafana/Prometheus, repair or explicitly label missing exporter targets, instrument retrieval and request events. | A fixed ten-request fresh-session cohort produces ten end-to-end correlated outcomes, including one simulated denial and fallback. Counters match completions, route/node/model known for 100%, telemetry lag ≤2 scrape intervals, zero prompts/secrets/identifiers in telemetry. Dashboards show missing series as unknown. |
| 3 — Distributed workers | Verify restricted Tensor queue and add optional worker routes only after model and reserve checks. No control-plane HA. | Two independent bounded requests run concurrently on different eligible nodes with independent receipts; measured timelines overlap. Simulated unavailable Qubit skips within 2 s health budget without host wake; controlled worker/lease failure yields no duplicate execution or unreconciled lease; zero OOM, unapproved offload or interactive reservation breaches. |
| 4 — Adaptive delegation | Codex plans; decision candidate recommends structured class; deterministic permit check, approved inputs, idempotent execution and verifier. | Across at least 20 paired sandbox tasks, ≥95% agreement with adjudicated safe route/fallback and 100% deny-case enforcement; a fresh authorized coding fixture is planned by Codex, partially implemented locally and independently tested. Zero pushes/deploys/privilege expansions; frontier tokens per successful task lower than all-frontier control without contextual correctness regression. |
| 5 — Optimization | Use the [benchmark protocol](BENCHMARKS.md); one variable per comparison; validate backend and runtime budgets. | Reproduce selected config on two separate runs; select only candidates meeting hard limits and quality noninferiority (≤5 percentage-point loss), with ≥15% improvement on a declared target at matched workload or reject the change. Report uncertainty and actual failures. |
| 6 — Continual learning | Explicit opt-in data rights, redaction, verified labels and isolated pinned train/validation/holdout splits; no automatic self-training. | Held-out improvement ≥5 points on target tasks with no safety/secret regression and ≤2-point loss on general quality; clean reproducible artifact lineage, rollback and separate deployment approval. |

## Activation and handoff gates

In the new conversation: verify the local pinned branch and commit, repeat prior critical readbacks with no mutations, compare live facts to the handoff, and stop at missing/broken prior functionality. The owner then explicitly authorizes the new development stage. Record proposed production revisions, affected hosts, exact diff, verified rollback and a separate approval before any live change. After a separately approved deployment, verify both the new feature and the unaffected existing paths from a fresh session. No silent config update, push, activation of background tasks, or provider change. A failed gate is an observation, not authorization to repair production.
