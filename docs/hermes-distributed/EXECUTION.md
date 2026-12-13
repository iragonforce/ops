# Distributed Hermes — execution directive

**Status:** Stage 0 audit completed and published. **Start implementing Stage 1 now.** This document is the current project instruction and supersedes earlier Stage 0 text requiring repeated audits, fresh-chat verification gates, large test cohorts, or separate authorization simply to begin the next development stage. See [baseline](BASELINE.md), [architecture](ARCHITECTURE.md), [decisions](DECISIONS.md), [roadmap](ROADMAP.md) and [handoff](HANDOFF.md) for supporting facts.

## Goal

Build one coordinated Hermes AI system across **nexus** (Debian 13, RX 6600 8 GiB VRAM, always-on), **tensor** (Arch, RTX 5070 12 GiB VRAM, interactive desktop), and **qubit** (M3 Pro, 18 GiB unified memory, often online but sometimes asleep). CLI, Photon, Telegram when configured, desktop, Kanban and cron should share project-scoped knowledge and a common routing policy while keeping private conversations separate. The user should ask a question or request work without manually selecting a model or machine.

The **frontier model/Codex is the primary planner/supervisor**. Delegate appropriate routine questions, tool use and coding subtasks to local models. Optimize for *correctly completed work*, frontier-token savings, latency and useful hardware utilization. Never sacrifice correctness or access controls merely to maximize local usage.

## Mandatory working style — implementation first

1. **Build the current stage end to end before testing it.** Inspect only files and live state needed for the actual implementation. Do not repeat Stage 0 or start with an audit, model survey, preflight test matrix, synthetic fault campaign, or another planning stage.
2. **At the end of each implemented stage, do one meaningful functional smoke test.** If it fails, fix the specific defect and rerun that check. Unit tests may be run where essential to completing code safely, but avoid repetitive checks during every edit. Defer comprehensive integration/regression/performance suites until the final stage, except where a risky change specifically warrants an additional targeted check.
3. **Commit completed work locally and update `HANDOFF.md`** with actual functionality, files, deployment state and next stage. Continue into the next stage in the same chat if practical; start a new chat only when context or reliability would benefit. A new chat should read this directive and latest handoff and begin building, not retest previous stages or ask for another audit.
4. **Keep the design proportional to a three-machine personal homelab.** Reuse Hermes's native delegation, Kanban, existing queues, Qdrant, existing Grafana/Prometheus and available inference backends. Do not add LangGraph, Kubernetes, a second queue, speculative failure architectures, complex distributed databases or dozens of hypothetical edge cases without a demonstrated need. Fix real blockers; record unrelated defects to handle in their relevant stage.
5. **Do not repeatedly ask permission to proceed with development.** This instruction authorizes working on implementation in an isolated branch/worktree through Stages 1–6 and making local commits. **It does not authorize** GitHub pushes/merges, production deployments, service restarts/configuration changes, disruptive GPU/model loads, destructive actions, Qdrant migrations, or exposure of private content. Request explicit approval for those actions, ideally in one concise batch per stage; while awaiting approval, implement all possible non-production work. Do not claim a feature is live if approval for activation has not been granted.

**Desired cycle:** Implement Stage 1 → one functional check → local commit → update handoff → Stage 2 → ... → Stage 6 → final end-to-end integration/quality evaluation. Use a new conversation only when useful. Avoid unnecessary intermediate reports, exhaustive coverage campaigns and invented approval gates.

## Fixed architecture and user decisions

- **Control plane:** Nexus is the authoritative gateway/coordinator, durable project task owner, Qdrant host, frontier access point and Grafana host. Tensor and qubit act as independent inference/execution workers. Do not synchronize live Hermes SQLite/session stores between machines. If nexus is down, the user manually starts standalone Hermes elsewhere; no automatic leader failover.
- **Ingress/context:** Support CLI, Photon, Telegram where genuinely connected, Kanban, desktop and scheduled tasks through established adapters. Project-specific durable context may be shared with proper scope; private chats remain private. Do not turn this into one globally shared transcript.
- **Routing:** Codex remains primary; use adaptive *subtask-boundary* delegation rather than swapping models on every token/command. A lightweight decision model can propose task type, difficulty, required capability and candidate worker. A small deterministic scheduler enforces access, model compatibility, VRAM budgets and availability; actual results and verification determine escalation. If local attempts are inappropriate or fail, route to Codex rather than looping indefinitely.
- **Model placement:** Optimize by measured hardware fit, not current installed model names. Nexus RX 6600 suits small routing/general inference; tensor RTX 5070 suits fast CUDA coding, local execution and fine-tuning; qubit's larger unified memory suits embeddings/large quantized review models when awake. Models should load **on demand** and unload when idle. Respect nexus's other services, tensor desktop/GPU ownership, and qubit's shared memory/sleep. Skip sleeping qubit; do not wake it automatically.
- **Separate inference and execution hosts:** A model may run on one node while a restricted tool executes on the repository-owning node, or in an isolated worktree when more appropriate. Existing Tensor guarded FIFO/admission and Hermes worker handoff are preferred to building a second scheduler.
- **Qdrant first for relevant knowledge:** Query existing Qdrant before shell inspection for questions about projects, homelab, past solutions or durable decisions; **not** before every unrelated command. Check retrieved relevance/provenance/freshness. Use narrow Git/live reads only when the retrieved evidence is insufficient or the current state matters. The retrieval index can contain source references; **long-term memory writes** should hold only verified solutions and durable decisions. Don't invent a live-state answer from an old Git passage.
- **Embeddings:** Current collection uses 4,096-dimensional cosine vectors and the established embedding family. A different embedding model/quantization must pass compatibility or be evaluated in a separate collection; do not mix unrelated vectors in production. Choose embeddings by retrieval quality, latency and footprint, not VRAM occupancy alone.
- **Secrets/approval:** Filter sensitive repository content before passing it to external frontier providers; don't log prompts, credentials or private context in Grafana. Autonomous scoped file edits, tests and local commits are permitted. Git push/merge, production changes, destructive operations and wider permissions always require explicit user approval.
- **Grafana:** Reuse the existing Nexus Grafana/Prometheus stack. Show useful GPU/VRAM/RAM, worker availability, queues, active model, routing reasons, latency, tokens and failures. The Stage 0 audit noted Tensor/Qubit exporter scrapes down; resolve them when needed for observability, not as a blocker for Stage 1.
- **Fine-tuning:** Later build a curated pipeline of successful, verified coding/tool/routing outcomes. Prefer RAG for changing homelab facts and LoRA/QLoRA for durable skills. Evaluate separate specialized model/adapters on unseen examples before enabling them. Don't automatically train on raw assistant responses.

## Work stages: implement fully, check once, commit, continue

**Stage 0 — DONE:** Three-host audit, architecture, benchmarks and Git handoff. Published baseline commit `adbf49b3f4cf906b89a9c4ce2c8efc38937cca49`. Do not reopen this audit absent a direct blocker.

**Stage 1 — Qdrant-first general assistant (START HERE):** Make the Nexus Hermes assistant query the existing Qdrant retrieval tool first for eligible project/home-lab questions across supported interfaces, with useful source path/revision evidence and narrow Git fallback when necessary. Avoid duplicate queries, unrelated shell investigation, and unverified long-term memory ingestion. Scope results by project/privacy. Deliver actual working behavior, not only test fixtures or docs. End with **one ordinary user-style question**, such as the Git-owned CraftControl backup timer `Persistent=true`, and confirm Qdrant itself supplied useful evidence. If deployment approval is needed, implement and request it once, then verify after activation.

**Stage 2 — Grafana:** Extend existing instrumentation with practical cross-node/model/route/retrieval metrics and concise dashboards. Fix real exporter connectivity issues. At the end, issue one task and confirm its node, chosen model and token/retrieval metrics appear. Don't build a parallel telemetry platform.

**Stage 3 — Distributed workers:** Allow Nexus, Tensor and opportunistic Qubit to serve appropriately sized on-demand models through existing Hermes routing/admission. Support availability, memory budget, queue and simple fallback. At the end, demonstrate two concurrent independent workloads on suitable nodes; an offline Qubit must be skipped normally. Keep GPU loads within hardware and desktop constraints.

**Stage 4 — Adaptive delegation:** Integrate the decision model with frontier-led orchestration and narrow task envelopes. Let Codex plan complex coding tasks, delegate safe bounded work locally, execute near the repo, collect results and escalate when needed. At the end, demonstrate one real but low-risk coding task with appropriate routing and successful local verification. No unauthorized Git push/deployment.

**Stage 5 — Optimization:** Compare a **small shortlist** of realistic models/backends and settings for each node (quantization, context/KV cache, load times, useful VRAM, caching, supported inference kernels). Choose configurations based on correctness and elapsed work, not headline TFLOPS. Benchmark only promising options, not every combination.

**Stage 6 — Specialization + final integration:** Implement curated success capture and a repeatable fine-tuning/adapter pipeline; train/evaluate a small focused coding/tool/routing specialization if enough clean examples exist. If there is not sufficient quality data, deliver the working pipeline and explicitly defer training rather than fabricating results. Now run the **single broader end-to-end evaluation**: entry point → Qdrant → adaptive delegation → multi-node execution → Grafana → durable verified memory, plus relevant safety/rollback checks.

## Deliverables and handoff

Use `iragonforce/ops` on a dedicated development branch/worktree, not a dirty production checkout. Preserve the Stage 0 audit in `BASELINE.md`. Work in the relevant existing configuration paths and document material decisions, not every trivial command. After each stage update `docs/hermes-distributed/HANDOFF.md` with:

- Stage completed and **what actually works** (or exactly what still awaits production approval).
- Relevant files/local commit and affected hosts.
- The **single meaningful outcome check**, not pages of repeated tests.
- Current blocker, if any, and the next stage.
- Short next-chat instruction only if a fresh chat is genuinely needed.

Do not stop just to ask "may I begin Stage N?" The user has requested steady progress through the whole project. Stop only for a necessary privilege/production/push approval, a real blocker, or a required new-session handoff. Do not silently override a denied approval.

## Start now

Read this file and the latest `HANDOFF.md`. Use `BASELINE.md` as existing evidence without repeating the Stage 0 audit. **Implement Stage 1 now**, including code/config changes in an isolated worktree. Finish the feature before its final focused test. Commit locally, update the handoff, and continue toward Stage 2 if no approval boundary or real blocker intervenes.
