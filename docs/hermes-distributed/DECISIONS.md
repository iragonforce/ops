# Stage 0 decisions and proposals

These choices define the proposed design, not permission to change running systems.

| Decision | Rationale and revisit condition |
| --- | --- |
| Keep Nexus authoritative; offer manual standalone recovery | Existing coordinator, credentials, context, gateway, scheduler and Qdrant. Qubit is optional and is never woken automatically. Revisit only with separate evidence and approval, not because one host is down. |
| Start with Qdrant-first general questions | Live tool and CPU fallback already exist; targeted tests on quality, staleness, project access and first-tool ordering are cheaper than building a second memory service. Keep Mem0 and unapproved indexes untouched. |
| Keep Codex supervision and Tensor guarded FIFO | Existing restricted analyst transport, lifecycle and leases solve worker isolation/residency for a bounded class. `nimble:latest` is a candidate, not authoritative risk policy. Advance only on measured savings against a deterministic policy plus Codex baseline. |
| Preserve separate state and network credentials | Git and explicitly allowed project artifacts are the cross-session handoff. No federated private transcript retrieval, shared auth DB, broader Ollama network exposure or copying worker state. Explicit owner approval governs all production effects, regardless of runtime approval flags. |
| No new orchestration/telemetry stack in initial pilot | Installed Hermes, Prometheus and Grafana provide enough for a bounded stage. Missing behavior must be proved against installed versions before adding a component. Reuse existing Git and rollback contracts; defer hybrid/shadow index, MLX service, new workers, benchmark load and fine-tuning until their gates. |

**Unresolved:** reconcile Nexus live image/config ownership versus Ops Git, prove actual per-surface identity and retrieval policy, establish Tensor runtime limits and Qubit serving suitability, and define enforceable reservations and acceptance for non-root worker routes. A scope or decision label in the assistant is not itself a security control.
