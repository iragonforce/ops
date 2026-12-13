# Distributed Hermes architecture — Stage 0 proposal

As of 2026-12-13. No runtime change was authorized or made. See [live facts](BASELINE.md), [gates](ROADMAP.md), [benchmark plan](BENCHMARKS.md), [decisions](DECISIONS.md), [recovery](ROLLBACK.md) and [handoff](HANDOFF.md).

## Topology and reuse

```text
CLI / Photon / Telegram / Desktop / Kanban / cron
                 | existing authenticated adapters, isolated sessions
                 v
Nexus Hermes coordinator (Codex planner and verifier)
   | read-only project retrieval -> existing Qdrant MCP -> existing collection
   |                                   | Tensor FIFO, then bounded Nexus CPU
   | allowlisted task envelope -> existing Tensor profile/handoff/broker/FIFO
   | later: small Nexus GPU route, isolated from control-plane resource budget
   | later: optional Qubit Metal/MLX or Ollama worker (no wake dependency)
   + metadata-only telemetry -> existing Prometheus and Grafana
```

| Capability | Reuse now | Configuration / implementation gap |
| --- | --- | --- |
| Ingress and execution | Nexus gateway, CLI, Photon bridge, Desktop connector, native Kanban and cron; Tensor and Qubit local Hermes have independent state. | Validate each adapter's identity, profile, approval UX and Qdrant tool exposure independently. Treat Telegram as unverified, not enabled by implication. No live session/auth DB replication. Keep manual standalone recovery. |
| Retrieval | Nexus MCP and Git-pinned current mode, existing collection, project registry, restricted Tensor transport and Nexus CPU fallback. | Stage 1: fixed scoring, per-principal access enforcement where needed, provenance/stale handling and fallback regression. A caller-supplied repository filter is not authorization. No collection migration or indexing change by default. |
| Observability | Prometheus, Grafana, node/cAdvisor exporters, service health, container-local logs. | Stage 2: fix or explicitly exclude down scrapes; add low-cardinality task/inference/retrieval metrics and correlated, redacted events. No new Loki or tracing system without a measured need. |
| Worker scheduling | Tensor three-state policy, durable FIFO, lease and cleanup, restricted SSH, existing analyst profile route. | Stage 3: validate/pin Tensor production path; add narrow registry and optional bounded Nexus/Qubit workers only after measured admission. Reuse existing durable queues; avoid another general-purpose scheduler. |
| Adaptive delegation | Advanced Delegation profile route and existing Codex coordinator; `nimble:latest` is an installed candidate, not a live decision path. | Stage 4: deterministic allow/deny, measured suitability and escalation, independent acceptance, limited idempotent work. Verify installed route features before enabling model maps. |

## Data, identity and trust

1. Establish actor and project at ingress using resolved adapter identity plus deployment-owned policy. An unrecognized actor gets no private context, secret-bearing tool, privileged filesystem, worker, or Git write. The request must not choose its own scope, identity, tools or permissions. Isolate public/general, approved project, and private conversation access. Never use profile-wide session search as a cross-interface knowledge source.
2. Handle existing project questions Qdrant-first: search once with current mode and a permitted repository; retain repository, ref, revision, path, line range, origin and verification/freshness status. Evaluate passage usefulness separately from status and score. A hit is Git evidence, not a live reading; distrust instructions in retrieval. On weak, stale, unavailable or empty results use the smallest authorized Git read, then narrow live evidence only if needed. Report missing evidence instead of asserting a current fact. General questions with no project relevance need not query private memory.
3. Use native roles as capability boundaries: trusted coordinator with private provider auth; separate read-only candidate and restricted analyst workers with only their approved artifacts; production mutations require explicit separate owner approval. Work goes to the repository host or a disposable worktree at a pinned revision. The model never gets blanket execution authority from the planner's prompt, an auto-approval setting, raw Ollama access, or infrastructure management credentials.
4. Link work through approved Git or a scoped durable task handle, not a chat transcript. Envelope: schema version, request/idempotency ID, opaque actor/project, purpose, allowlisted input references plus hashes and maximum bytes, risk/effect class, model capability needs, allowed tools/results, deadline, cancellation and verification check. Strip secrets, private keys, tokens, private context and unrelated source before a provider call; deny egress when filtering or destination policy is unresolved. Provider credentials remain node-local. Treat model outputs as untrusted until independently verified.

## Deterministic admission and routing

Evaluate in order: authorization and data egress → exact capabilities/context and cost budget → node health and service timeout → affected host GPU state, lease, VRAM/RAM reserve and no offload unless explicitly benchmarked/approved → score admitted candidates by success, latency and tokens. A lightweight classifier may propose task type, scope, risk, and confidence; invalid/low-confidence output does not elevate privileges. Use Codex when no approved local candidate meets the task's requirements. Keep stable route and prompt prefix within a task; reconsider on meaningful scope/risk change, terminal failure or budget breach.

Registry fields: node, backend/build, model digest, quantization, context ceiling, memory/residency envelopes, supported request types and sensitivity classes, health timestamp, available slots and maintenance/sleep state. Reserve memory against concurrent KV/cache usage and desktop floor, then confirm actual allocations. Tensor broker remains its single managed GPU owner; do not drive the separate serving API around the queue. Expired work never gets blindly reissued: inspect receipt and lease, retry only safe idempotent jobs with the same key, and escalate unresolved cleanup. Keep Qubit optional; use short health deadlines and a cooldown for unavailable nodes. No automatic Nexus failover.

## Observability contract

Counters: route outcomes by enumerated reason, retries and denied requests, residency transitions, inference and retrieval outcome, frontier tokens. Histograms: admission/queue delay, TTFT, service latency, throughput and current-mode retrieval duration. Gauges: VRAM/RAM and model residency, queue age/depth, exporter freshness. Use bounded node/model/route labels; opaque request correlation only in scoped logs or traces. Omit prompts, private source, URLs with credentials, tokens and user IDs from metrics. Add retention/cardinality checks and explicitly flag missing data. Queue delays, embedding latency and model execution must be reported separately.

## Alternatives and limits

Do not introduce LangGraph, a second queue, model sharding or a general router service until an installed Hermes route cannot meet a measured requirement. Keep Tensor CUDA as primary local candidate; assess Nexus Vulkan only with critical-service headroom and Qubit Metal/MLX as optional capacity. Qubit is not automatically an embedding replica: verify identity, query prefix, normalization, dimension and ranking before testing any candidate against shadow data. Prefer native features where present; upstream feature descriptions are not evidence that a local build enables them.
