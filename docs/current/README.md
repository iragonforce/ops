# Current infrastructure facts

**Staged proposal (not deployed):** [directed rsync peer folders with LAN-first failover](rsync-directed-pairs.md). This is a breaking replacement for the live three-way broadcast mesh. Keep both existing timers in place until the coordinated preflight and cutover are accepted.


Three-host [rsync mesh](rsync-mesh.md): Nexus↔Tensor (LAN), Nexus↔Qubit (Tailscale), Tensor↔Qubit (Tailscale). Original file replication is deployed and nine copies were verified on 2026-12-09. Deletion/recreation journals are now deployed on both Linux coordinators, and a six-transition, three-host live test passed on 2026-12-09. Offline recovery, reboot persistence and concurrent-edit conflicts remain unverified.

Verified 2026-11-06 unless marked otherwise. Task-specific physical acceptance remains separate.

| Host | Role | Agent state | Access |
|---|---|---|---|
| qubit | macOS control machine | Codex CLI 0.167.0; Nexus Hermes SSH launcher; local Hermes `neuron` profile (embedding admission disabled) | Existing strict-key SSH route works |
| tensor | Arch desktop | Native Hermes defaults to local llama.cpp with `qwen3.8-27b-iq3` (verified 2026-11-30) | SSH command channel restored by owner; no agent-side repair |
| nexus | Debian 13 NAS/Docker/KVM | Codex CLI 0.166.0; Hermes v0.21.6 Coordinator, native Kanban and openai-codex provider; redundant Qwen Hermes and Paperclip retired | Local execution host for this implementation |

See [Qdrant coverage and recovery](hermes-memory-gap-recovery.md) for the current Git-backed writer, and [query routes](hermes-qdrant-memory.md) for fallback limits.

## Main Hermes

### Open the ops workspace on Nexus

Since 2026-12-01, running `/usr/local/bin/hermes` without arguments on Nexus opens the shared TUI in `/opt/data/workspace/ops`. Use `hermes --tui --in /opt/data/workspace/homelab-context` to select the preserved historical workspace. Client-side launcher deployments and the existing gateway's working directory are separate; open sessions keep their original context.

A fresh no-argument TUI launch displayed the Ops workspace; the explicit legacy TUI launch used the historical directory. With the Ops workspace bound, the installed Hermes prompt renderer selected only the repository root `AGENTS.md` and profile identity `SOUL.md`, and included the existing `USER.md` and `MEMORY.md` profile blocks. No nested `AGENTS.md` is tracked in this checkout. The rendered context tier fell from 12,179 characters in the legacy workspace to 4,161 in Ops (not a token-savings measurement). An explicit classic CLI one-shot in Ops also persisted a provider reply. The full live TUI request payload was not captured.

Targeted rollback: reproduce the prior `/usr/local/bin/hermes` by changing only its default workspace literal back to `/opt/data/workspace/homelab-context`. Confirm SHA-256 `590176fedc65d8ab7cb91480ac1ee87c145197ffa51e1062706b6723f6c3ae97` before guarded deployment. No sessions, memory or authentication need restoration.

### Runtime and providers


As verified on 2026-11-30, Nexus Hermes defaults to `openai-codex` /
`gpt-6-sol`. Its fallback chain is empty after removal of two rejected
Antigravity aliases. The primary passed a one-shot inference test on
2026-11-08. Its Kanban dashboard is at `https://hermes.blinkwired.com` behind Authentik.

On 2026-11-12, the `fallback_providers` chain was set to
`antigravity-agy` / `claude-sonnet-4-6`, followed by
`antigravity-agy` / `gemini-3.8-flash-medium`. Both aliases were removed after
the installed CLI rejected them. At the time of the November 12 check, the container's
existing `agy` 1.4.11 installation and signed-in credential
passed status checks. A one-shot Hermes request through Claude
Sonnet 4.6 returned successfully; after restart, the gateway's
health endpoint passed. Dashboard and messaging runs remain
unverified. See
[`2026-11-12-hermes-antigravity-fallback.md`](../changes/2026-11-12-hermes-antigravity-fallback.md)
and
[`2026-11-12-hermes-fallback-order.md`](../changes/2026-11-12-hermes-fallback-order.md).

Tensor's independent native Hermes defaults to `custom` / `qwen3.8-27b-iq3`
via local llama.cpp at `http://127.0.0.1:8080/v1` (verified 2026-11-30).
The earlier Ollama configuration used `http://127.0.0.1:11434/v1` and defaulted
to `gpt-oss:20b`, whose inference was unverified. A temporary `qwen3.5:9b`
override passed entirely on the RTX 5070.

The duplicate Nexus `qwen-hermes`, Paperclip, API relays,
Knowledge Bridge and Spectrum containers have been retired.
Historical Paperclip, Qwen and OpenClaw data is preserved.
The Knowledge Bridge anonymous Docker volume remains present,
with a verified archive under
`/srv/containers/data/hermes/legacy-backups/knowledge-bridge/`.
Do not prune that volume or delete historical directories
without a separate retention decision.

Native Hermes Kanban is the selected task system, but automated
specialist routing, production handoffs and crash recovery are
not yet accepted. The archived `infra-pilot` board remains
historical evidence, not active production intake.


Maintained Compose: `/srv/containers/compose/hermes/compose.yaml`. Persistent host directory `/srv/containers/data/hermes/data` is container `/opt/data`. On 2026-11-07, dormant `devops` and `research` profiles were added for the completed, now-archived pilot; see [specialist status](specialists.md). The November 7 specialist pilot remains archived; autonomous specialist execution requires separate acceptance testing and authorization. The supervised main process runs as UID 10000; Docker's configured root user does not describe that process's UID.

At audit, `state.db` held 106 sessions/13,672 messages and native FTS queries worked. Native session search appeared 22 times in four retained sessions. Saved main model was `gpt-6-sol`; no model change is authorized by this project.

Main memory was repaired on 2026-11-06: 1,152 characters in three entries against the unchanged 2,200-character limit. The prior 3,878-character memory blocked additions and contained obsolete topology. USER.md was preserved. See the knowledge change record for exact native import/search results and rollback.

On 2026-11-30, the explicit Nexus ops entry point rendered 12,713 characters
across the project, identity, user and memory blocks, down from 16,734.
`USER.md` fit its existing limit at 1,156 of 1,375 characters. The default
profile keeps stable preferences in `USER.md` and retrieval pointers in
`MEMORY.md`; the live `SOUL.md` matches its tracked source. A provider-free
pre-session check confirmed `ops/AGENTS.md` as the project instruction source.
Open a fresh ops session to pick up the revised context. Protected originals
are retained in `/opt/data/backups/` for file-scoped recovery.

## History and evidence

Existing archive: `/srv/containers/data/paperclip/migrations/20261017/public/history.sqlite`, 101,524 distinct chunks and 176,389 occurrences. The source manifest contains Codex rollout files from Qubit (8), Tensor (116), Nexus (2). Private originals remain in sibling `private/archives`. Historical redaction was best-effort; none of those contents belongs in Git.

Three selected archived Codex conversations (one per host) now have native Hermes sessions and verified keyword retrieval. The private deduplication/provenance ledger is `/opt/data/import-ledger/codex.json`. Native `hermes sessions import --from codex FILE` imports conversation text, omits tool outputs, and creates a new ID on every import. Native `import-agent codex` imports agent setup, not session history. Preserve provenance and deduplicate explicitly. Do not resume imported historical tasks as new infrastructure commands.

## Stable boundaries

Nexus Compose `/srv/containers/compose`; data `/srv/containers/data`; builds `/srv/containers/builds`; private credentials `/etc/nexus/secrets`. Container `/mnt/fast` maps active host data, not the original pool root. Preserve storage datasets, radio identities, VLANs and routes. Sonoff is Zigbee2MQTT, Nordic Thread/OTBR, ZBT-1 spare. Tensor visual standby keeps processes/network awake.

Bitwarden delivers main Nexus API bindings through `agent-secrets.service` into `/run/agent-credentials`. Bootstrap is TPM encrypted. Active provider OAuth stays in existing private stores. Qubit Keychain migration was previously verified locally; SSH Keychain access remains limited.

## Existing issues outside this task

Tensor reported failed NFS mount/recovery, boot-notification, system Ollama, wake-source and Ethernet-stability units after connectivity returned. No repair attempted. An independent user Ollama instance or other endpoint must be inspected before claiming model service failure from the system-unit result.

Physical desktop, clipboard, display and radio acceptance cannot be inferred from configuration or container health. Preserve dated pending records.

## Syncthing and Hermes fast-pool storage

Verified on Nexus, 2026-11-11.

- Syncthing Compose project: `nexus-syncthing`.
- Six retained shares: project, screenshots, downloads,
  documents, 3d-models and secondBrain.
- The first five use host directories `/mnt/fast/<folder>`.
- secondBrain remains `/home/iragonforce/secondBrain`.
- The three `homelab-unified-*` Syncthing shares were removed
  on Nexus; the owner also reported their removal on Tensor
  and Qubit. Local files and directories were retained.
- All six Nexus folders reached idle with zero pending
  files, deletions and reported errors. Both peers were
  connected at verification.
- Hermes retains `/srv/containers/data` mounted at
  `/mnt/fast` inside its container, with five specific
  `/mnt/fast/<folder>` bind mounts overriding the old paths.
- Hermes UID 10000 filesystem access and container health
  passed. Kanban board directories and profile instructions
  remained accessible.
- Original directories remain for recovery and may diverge
  from the new synchronized locations.
- Kanban application-level functionality has not been
  independently acceptance-tested after recreation.

See `docs/changes/2026-11-11-syncthing-hermes-storage.md`.
## Tensor GPU admission and local tool calling

Tensor runs its managed GPU workloads through one FIFO and one exclusive lease.
Confirmed visual standby permits IDLE reclamation and admission. The lease
commits ACTIVE before a model starts and stays exclusive through inference and
cleanup. Desktop resume withdraws new admissions immediately. A running task
finishes and releases into USER if the desktop has resumed, or IDLE otherwise.
The worker reconciles abandoned preparation and worker claims automatically.

The FIFO serves Qdrant's installed Ollama embedding model, restricted-broker
Qwen, VoxCPM2 and native MinerU PDF conversion. The MinerU WebUI runs its
interactive conversions on CPU. Legacy synchronous Hermes and VoxCPM2
commands share the same lease and defer to queued work. Read the scheduler
state with `python3 ~/.local/share/tensor-gpu/tensor_gpu_embedding.py gpu-state`.
Use `power-state logs --follow` for scheduler, reclamation and job events,
or `power-state gpu-jobs --kind tts_wav` for timestamped durable receipts
(`mineru_pdf`, `qwen_chat`, and `embedding_batch` are also supported).
Direct unmanaged model calls do not appear in the FIFO history.
- Verified: Tensor's standby admission stops verified `wallpaper-engine-sync.service` renderers before GPU reclaim, as checked by the live admission preflight.
- Verified: Tensor's standby admission preserves verified SwayNC and local SwayOSD GPU contexts and still refuses unknown compute, as checked in `shared/scripts/tensor-gpu-systemd-adapter.py` and its admission regressions.

See the [live admission preflight verification](../changes/2026-12-15-gpu-swayosd-admission.md).
See [scheduler deployment and rollback](../changes/2026-12-07-tensor-three-state-gpu-scheduler.md).

The existing Nexus broker commits durable submissions before contacting
Tensor and automatically reconciles their Tensor receipts after an outage.
The Tensor machine still uses only USER, IDLE and ACTIVE.
[Offline submission](../changes/2026-12-07-tensor-offline-gpu-handoff.md)

On November 27, 2026, a local Hermes run with Ollama's `qwen3.5:27b` invoked the read-only `tensor_local_models` tool and returned the installed model names. Ollama unloaded the model and released the lease afterward. That test covered Tensor-local tool calling. Direct Ollama clients can bypass admission. The later [isolated Nexus worker acceptance](specialists.md#production-acceptance--2026-12-01) used a disposable broker and credential. [November 27 acceptance record](https://github.com/iragonforce/ops/blob/df4278d42c19485823df5408d26735250d44d0b0/docs/changes/2026-11-27-tensor-gpu-live-admission.md)
