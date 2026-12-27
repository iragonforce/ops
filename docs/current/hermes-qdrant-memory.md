# Hermes → Qdrant historical findings

Ordinary Nexus Hermes uses the Git-owned MCP search adapter at
`/opt/data/workspace/ops/shared/scripts/qdrant-memory-hermes-mcp.py`.
Search gives the existing Tensor FIFO up to eight seconds with the fallback
enabled. An explicit USER refusal can use the verified Nexus Q4 query model.
After an uncertain submission or reply the adapter falls back to Git rather
than starting another inference. It reserves three seconds for retrieval and
Git. The CPU route checks the approved digest and 4,096-dimensional response.
The 29.5-second deadline covers both routes, Qdrant and Git verification.
If both routes fail, the coordinator continues with Git under its existing
one-search policy.

The Nexus runtime uses `qdrant-query-embedding` from the Qdrant Compose
definition and a read-only store at `/srv/containers/data/qdrant-query-embedding`.
Provision that store with `qwen3-embedding:8b-q4_K_M` using the same pinned
Ollama image in a temporary writable container, confirm the model digest
`64b933495768fbd3b87c20583d379728a07471e0c66733a9df87cd1901b3c44b`,
then start only `qdrant-query-embedding` in the existing Compose project.
The normal service publishes no host ports and has four vCPUs, a 6 GiB
memory cap, zero additional swap, and one inference slot. Nexus Hermes
enables it with `mcp_servers.qdrant_memory.env.QDRANT_MEMORY_QUERY_FALLBACK_URL`
set to `http://qdrant-query-embedding:11434`. Removing that setting restores
the Tensor-only query path. The durable document writer uses Tensor FP16.

## Registered GitHub projects

`inventory/project-memory.json` registers public engineering repositories and
their published branches. The existing Qdrant service's atomic pre-step
fetches them anonymously into private bare Git mirrors under
`/opt/data/state/qdrant-memory/project-git`. It queues new or modified dated
reports in `docs/changes/` and technical records in `docs/current/`. Each
repository and branch has its own revision cursor. Existing Ops requests,
selection files, IDs and cursors retain their format.

The deployed atomic service uses `--deterministic-only`. Exact visible
`- Verified: ...` bullets in eligible sources produce records. Other blobs
are skipped, not parked for Gemini. Existing selections retain their IDs;
`deferred-atomic` supports reviewed, reversible retirement. This setting does
not change the separate historical chat and compaction selectors.

See [coverage and recovery](hermes-memory-gap-recovery.md) for the current
verification procedure. Tensor is the only enabled document embedding host.
The coordinator checks broker ownership before dispatch and leaves new work
pending when admission is unavailable. The Nexus CPU query model does not
qualify as an FP16 document writer. The Qubit and Nexus FP16 capacity gates
are closed; local worker probes do not prove an inference took place.

Project points include the public repository, branch, exact Git SHA and
source lines. Search with `repository` to focus on one authorized project.
Use `current=true` for current excerpts and `current=false` for dated
reports. Current search checks the exact excerpt against the latest
successfully mirrored published revision. An edited or removed excerpt
stays in historical retrieval and drops out of current search after the
next successful fetch. A rewritten public branch archives its old Git tip
inside the mirror before following the new tip. The writer can still verify
queued evidence from earlier accepted revisions. Project source stays in
its own repository.

Current mode returns `git_unavailable` with `fallback=git` and
`retry=false` when the approved published ref cannot be verified. The
reply preserves the request ID and exits before embedding or querying
Qdrant. A completed search with no accepted passages returns successful
`no_matches`. An explicitly historical lookup keeps its own eligibility.

Interactive embeddings have separate queue identities and a single attempt.
An unclaimed interactive row is eligible for cancellation after 30 seconds,
applied on the next queue inspection or claim. A running lease stays fenced
under the existing worker lifecycle. Scheduled indexing keeps its existing
deduplicated writer receipts and checkpoint rules.

On December 6, the configured Nexus MCP entry point and the installed Tensor
handoff and queue files matched the reviewed `4118241` contents. One ordinary
MCP lookup returned `queue_timeout` with `fallback=git` and `retry=false`
in 28.57 seconds. Tensor row 164 was cancelled as `interactive_deadline`
after 30.59 seconds with zero attempts. This verifies the interactive
retrieval deadline and abandoned-job fencing through the deployed embedding
route.

Scope: default Hermes profile only. The main session database at container `/opt/data/state.db` (Nexus `/srv/containers/data/hermes/data/state.db`) is opened in SQLite read-only/query-only mode. The exporter `shared/scripts/hermes-compaction-export.py` selects parent sessions with `end_reason=compression` and summary-marked messages in their child sessions. Incomplete parent/child lineages are ignored until a later sync; a single read transaction gives the lineage query a consistent snapshot. Existing profiles' databases, `MEMORY.md`, `USER.md`, compression engine, and existing Qdrant origins are untouched.

`shared/scripts/qdrant-memory.py sync-hermes` uses the existing Qdrant collection and Tensor `qwen3-embedding:8b-fp16` model (4096 dimensions). It splits summary sections into individual Markdown list items, rejects oversized, multi-topic, sensitive, personal/financial and ambiguous items, and requires an exact public Git-tracked source path before indexing. Both existing credential expressions are applied. Rejected items are counted by reason but their text is never logged; they remain in the original protected session store only. This deliberately sacrifices recall rather than auto-publishing unreviewed private summary contents. A Git path is a traceability gate, **not proof that an agent assertion was true**. Automatically indexed points are tagged `agent_summary_historical_unverified`, `historical_only=true`, low confidence, original observation date and session/compaction/message IDs; the separately reviewed backfill has explicit review/verification labels. Before acting, consult current ops documentation and inspect live state. A path and a summary do not establish current configuration.

Each record uses a deterministic UUID based on the lineage and item ordinal, a SHA-256 hash of the screened text, and `origin=hermes_session`. The separate origin is filtered independently. Embedding batches are bounded to three; Qdrant upserts wait for acknowledgment and are read back before the per-compaction checkpoint advances. The checkpoint is an atomic, mode-0600 JSON file under the private Hermes container state path `/opt/data/state/qdrant-memory/hermes-compaction-checkpoint.json`; it contains IDs and an integrity digest, no transcript. A process lock in the same mode-0700 directory rejects concurrent runs. An interrupted temporary checkpoint file is safely replaced on the next locked run. Reconciliation compares IDs/hashes with Qdrant even after checkpoint completion, so interrupted upserts or missing points retry. No automatic pruning occurs. Qdrant or Ollama failure leaves the checkpoint at the last confirmed compaction; the next scheduled run retries. Do not expose private session data through the manual inbox or public Git.

The Nexus `qdrant-memory.timer` (one hour after previous inactivity, plus the existing path watcher) starts `qdrant-memory.service`. The existing inbox command still runs as `iragonforce`; two `ExecStartPost=+` commands use root only to enter the **existing** `hermes` container, executing compaction and chat syncs as UID 10000, which owns the session database. The container uses `http://qdrant:6333`; the host inbox still uses its existing localhost endpoint. This is not a new scheduler or service. If the inbox command fails, systemd skips ExecStartPost and the next timer run must recover; monitor the unit result. The historical rollout staged a copy at `/opt/data/mcp/qdrant-memory-hermes-mcp.py`. The current MCP command runs the file from the public Ops Git checkout above. Direct MCP searches can explicitly select `hermes_session` and `hermes_chat`. Existing TUI sessions may need `/reload-mcp` to pick up a changed schema.

Operator checks: `sync-hermes --dry-run` requires `QDRANT_MEMORY_INDEXERS`, `QDRANT_MEMORY_OPS`, and `QDRANT_MEMORY_QDRANT` set to the container paths/URL when run inside Hermes; `sync-chat --dry-run` also needs `QDRANT_MEMORY_STATE`. Live automated runs use the unit's explicit environment. Review only protected staged findings, never whole summaries or transcripts in terminal logs. Qdrant `/points/count` with an origin filter and `/points` exact IDs verify write effects; `knowledge_search` with `origins=["hermes_session"]` or `["hermes_chat"]` and `knowledge_read` verify retrieval and provenance. A deliberately conservative selector may index **zero** findings from a turn or compaction; that is safer than treating an unverified statement as an approved fact.

Backfill: the automatic selector quarantined unsupported items, while two distinct summary items were individually reviewed against public Git documentation, paraphrased as an incident and a decision, and added through the same bounded indexer. Their protected review manifests live under `/opt/data/state/qdrant-memory/review/` (mode 0600) and are **not** a watched inbox. The normal scheduler never prunes them. Do not interpret this one-time curated backfill as approval to index arbitrary older summaries automatically.

Production lifecycle acceptance: on November 23 at 20:31 EST, the existing timer processed a genuinely new completed default-profile lineage from parent `20261123_192740_87a70e` into child `20261123_202116_2b03c9`. Three conservative, historical-only findings were added, advancing the private checkpoint from 36 to 37 completed compactions; all five other origins retained their previous counts. A fresh MCP process found the new origin and read each exact ID; a subsequent sync reported `new_or_changed=0`. The content was rechecked against both existing credential expressions and its content hashes without printing private summary text. Automatic selection remains a heuristic: these low-confidence, Git-path-referenced historical agent reports are **not verified current facts**.

Heading-only Markdown remediation was deployed on November 24 after explicit approval for exactly 418 heading-only deletions. The staging record is `docs/changes/2026-11-23-qdrant-heading-chunks.md`; the controlled migration, fresh protected snapshot and exact manifests are documented in `docs/changes/2026-11-24-qdrant-heading-migration.md`. Origin counts at the migration gates: `ops=1947` (including **four preserved** unmatched substantive historical points), `obsidian_history=780`, `manual_inbox=1128`, `git_history=18`, `git_repo_snapshot=1042`, `hermes_session=6`. Subsequent indexing of the public migration documentation raised `ops` to **1954** without deletion. The existing timer and path watcher were restored; a normal service run reconciled the inbox with zero changes and the Hermes post-step without new findings. These counts are dated observations, not a guarantee about later writes. The original snapshot from the staging record predates three Hermes points and must never be restored wholesale to production. On November 24 the existing Gemini auditor `b26206c99ed1` was temporarily changed from daily `gemini-3.8-flash` to hourly `gemini-3.1-pro`; that model proved unavailable. A later native cron readback at 11:02 EST showed the **same job** hourly and back on `gemini-3.8-flash` with the Antigravity provider, enabled, `last_status=ok` from its 10:07 run. The intervening change was not made by this task and its actor is unknown; do not revert it to 3.1 Pro. The auditor remains read-only and is **not** a chat extractor. See `docs/changes/2026-11-24-qdrant-chat-memory-request.md` for the independently staged chat-ingestion path and deployment status.

## Completed-chat selector (deployed November 24)

`qdrant-memory.py sync-chat` runs alongside, not instead of, `sync-hermes`. The candidate scanner reads a query-only SQLite snapshot of the default profile's persisted TUI, CLI and Photon turns; it requires an assistant plain-text `finish_reason=stop`, an active user/answer pair, and no subsequent failed-turn marker before the next user message. Cron, delegated, one-shot and other-profile sessions are excluded. The original settled-turn selector waited two minutes and used a protected forward-only `hermes-chat-checkpoint.json` (bootstrapped at message ID `27021`); its existing points and checkpoint are retained for rollback. As of November 26, the live writer uses **session-close-only** selection: a separate forward-only `hermes-closed-chat-checkpoint.json` records durable close order and turn progress, so an open session cannot be skipped by a later close. `compression`, unclosed sessions and automatic orphan cleanup do not qualify; only explicit close/reset/switch and normal CLI/TUI shutdown reasons do. The `on_session_finalize` hook writes one fixed byte to a private marker (no chat content), which wakes the existing Nexus `.path` unit; its two-second service preflight lets the session row close, and the hourly timer recovers missed/racing notifications. TUI and gateway processes must load the new hook at their next process start; an existing process does not dynamically gain it. The writer uses Antigravity (`gemini-4-hydrogen-high`), Ollama embeddings, the existing collection and MCP bridge, with `hermes_chat` as a non-pruning origin. The separate read-only Gemini auditor was verified on November 26 at **every 720 minutes (12 hours)** on `gemini-3.8-flash`; it cannot write or correct points and is not an ingestion trigger.

Only bounded user/final-answer pairs passing two credential scanners, a personal-data gate and size limits are sent to Gemini. Tool traces, intermediate thoughts, full sessions and rejected material are not sent or stored in Qdrant. Gemini returns at most two JSON findings; the writer validates text and topic again, embeds accepted findings locally, checks the exact Qdrant IDs/hashes, then advances the private cursor. It retries model/Qdrant failures without cursor advancement, deduplicates exact content hashes against the existing Hermes compaction origin, and never prunes. Points are tagged `historical_only=true`, `conversation_historical_unverified` and low confidence; model-selected claims still require authoritative source/live checks before operational changes. Privacy filters are conservative, not a guarantee against every unexpected personal string. A fresh MCP process is needed to load the new origin. The 34 affected tests passed. A real settled default-profile CLI turn was selected into exactly two `hermes_chat` points, both with matching content hashes and 4096-dimensional vectors; a fresh MCP search/read returned both, and a repeated sync added none. See the November 24 change record for exact IDs and rollback.

## Git-backed project closeout

On 2026-12-01 the existing path/timer-backed service indexed the newly deployed Nexus Ops launcher and instructions from `fcd9a54`. The 17:14 EST Ops step upserted 13 changed/new passages and retained nine stale points, with no pruning. Default MCP search returned the new launcher passage (`2f7ebc8f-0e64-5b25-8d71-226ab0fb2a00`) with its verified Git reference; exact-ID read returned the same source text without the search-time Git attestation. Use source filtering for historical research and confirm current facts in Git when results disagree or are weak. The three previously imported Codex sessions still resolve in the native database; no archive was bulk imported.

The same service run still failed in the optional closed-chat post-step with its cursor unchanged. A synthetic empty-facts probe isolated the error: the existing provider bridge sends `--model gemini-3.8-flash-high --effort high`, and the installed Antigravity CLI rejects that combination. In probe-only calls without `--effort`, it also rejected both the suffixed and base model names as unrecognized. This does not block the preceding Ops index or compaction reconciliation. Keep retries and history intact; revalidate a supported model/provider combination before changing the selector route. This was a model-selection error, not an authentication failure.

On December 2 the scheduled selector used its existing Google Antigravity OAuth route as UID 10000. The supported Hydrogen model passed the authenticated synthetic probe and the normal 00:32 Toronto timer run. That run processed six eligible turns and indexed two findings. The existing cursor advanced through normal readback and passed its integrity check. The source fix is `62ff007`, and the mounted scheduler checkout deployed `97341b6`.

Record verified project outcomes in concise, non-sensitive `ops` Markdown (typically `docs/current/` plus a meaningful `docs/changes/` record), then commit, push, and safely fast-forward the **Nexus** `~/ops` checkout. The existing hourly `qdrant-memory.service` runs `sync-ops` after its inbox step, **before** the existing Hermes compaction/chat steps so a transient Gemini failure cannot block project-document indexing. This reuses the existing `homelab-index-ops.py` indexer and collection: it embeds only changed/new `origin=ops` passages, confirms their stored hashes, and retains stale passages for explicit review rather than silently deleting them. No second service, collection, memory provider or repository history index was added. The indexer scans local Markdown, so `sync-ops` skips a run if any Markdown in that checkout is staged, modified, untracked or ignored; it retries at the next hourly run after commit. An unrelated dirty non-Markdown host configuration does not block it. A concurrent commit or Markdown edit fails the post-step and retries. The existing manual `qdrant-memory update ops` remains available.

**A GitHub push by itself is not a deployment to Nexus.** This service does not fetch, reset, merge or index the private `ops-private` checkout. If the Nexus checkout has not safely advanced to the new public revision, it cannot embed that document. After the service runs, check its result and use `knowledge_search` with `origins=["ops"]` followed by `knowledge_read` for source/heading and exact point verification. The scheduled chat selector remains supplementary and may select zero facts; it does not replace a reviewed project record. See `docs/changes/2026-11-25-qdrant-ops-project-closeout.md` for deployment acceptance and targeted rollback.

Live acceptance on November 25: the corrected existing service ran inbox, `sync-ops`, compaction and chat in that order and exited successfully. It embedded six changed/new `ops` passages from the committed Nexus checkout, retained four previously stale passages without deletion, and a repeat `sync-ops` found zero changes. Exact point hashes/vectors and an origin-filtered MCP search/read verified the new project record. The existing timer and path watcher remained active. An earlier run with ops sync last was blocked by a transient Gemini failure; the corrected order prevents that failure from withholding Git-backed project documents. This acceptance covers the local committed checkout, not an unpulled GitHub push.

An unfiltered `knowledge_search` defaults to current mode. The bridge checks Ops passages against the public checkout's local `origin/consolidate` ref and other project excerpts against their registered published refs. It cites the verified commit. If no passage matches, consult Git directly. Use explicit origin filters and `knowledge_read` for historical evidence, or `current=false` for an unrestricted search. Use live checks to confirm deployed state.

The default Nexus coordinator uses one early current-mode search for nontrivial investigations of known infrastructure. When it needs more setup history, it checks Git directly. It uses session history for specific prior observations absent from Git. See the [retrieval and wallpaper latency change record](../changes/2026-12-04-hermes-retrieval-and-wallpaper-latency.md) for acceptance evidence.

### Check ops-readiness before reconciliation

For the scheduled Nexus document lane use `QDRANT_MEMORY_OPS_DOCS_ROOT=$HOME/worktrees/ops/qdrant-published-docs python3 -B ~/worktrees/ops/qdrant-writer-release/shared/scripts/qdrant-memory.py ops-readiness`. It checks the dedicated tree against the local tracking ref, not the remote. Only a real sync fetches and fast-forwards. Do not repair a dirty operator checkout to unblock this lane. The following legacy exit codes apply without the dedicated override:

- `0` — Eligible for local Markdown reconciliation. Unrelated non-Markdown edits are allowed.
- `1` — Invalid checkout or failed Git diagnostic.
- `2` — Staged, modified, untracked or ignored Markdown blocks reconciliation. Commit the intended Markdown changes or resolve the drafts before retrying.

### Tensor Ollama availability

On the `tensor` host, Checkmk's `Ollama API` service runs from the Nexus Checkmk container. It expects HTTP 200 from `GET http://192.168.1.3:11434/api/tags` within five seconds on the site's existing check and retry schedule. The probe checks LAN access to the daemon. The Nexus indexer hands off embedding jobs over SSH, and the Tensor worker calls `127.0.0.1:11434/api/embed`, so queue health and embedding success require separate evidence.

The Git-managed rule is `95-tensor-ollama.mk` in the Checkmk site's `etc/check_mk/conf.d/`. To roll back a rule revision, deploy the prior Git version and reload the Checkmk core with `cmk -O`. To remove the initial rule, remove only that deployed file and reload the core.

Problem and recovery events go only to the internal `Tensor Ollama Incident Enrichment` n8n workflow. The Checkmk integration rule is `wato/zz-tensor-ollama-integration.mk`. It grants the existing read account access to this service and excludes the service from existing delivery rules. n8n accepts the webhook from the Checkmk container's proxy-backend address and reads current Checkmk and Prometheus evidence. Roll back by restoring the previous `95-tensor-ollama.mk` with notifications disabled and reloading Checkmk before removing the integration rule, deactivating the workflow, and removing its dedicated credential binding.

The Git workflow in `bc24d9f` and `8e04b09` adds bounded exporter and boot
evidence, distinguishes recent startup from a persistent endpoint or shared
path failure, and emits impact, confidence, missing evidence and owner action.
On December 2 the signed-in owner editor published the enhancement in place
to workflow `Q6fOllamaEnrich01`. Its active version is
`fc0a4eaf-75fc-4814-ad61-450cee834e01`. Keep
`18d3b7f7-608c-44b5-a999-0395697cebcd` as the rollback version. Use the
authenticated editor for rollback because a regular-mode in-place CLI import
deactivates the published workflow. The publication and isolated replay
evidence are recorded separately. [Publication record](../changes/2026-12-02-n8n-tensor-enrichment-publication.md)

## Audit findings and reviewed correction

The recurring Hermes audit uses Gemini Hydrogen High to review eligible public evidence against published Git. Its private checkpoint records point IDs, evidence dispositions and provider outcomes. Unsupported sources remain in their original historical collections of points and their contents stay on Nexus.

To correct an obsolete Ops passage, correct and publish its source, then reconcile the replacement with the existing Ops indexer. Use the audit's exact-ID supersession operation only when the current replacement and attributable historical Git change both verify. It saves the old payload and vector before marking the obsolete point. Current retrieval requires the published source and ignores the verified superseded payload. An exact read retains access to the original evidence. For an incorrect manual inbox point, correct the reviewed source through the existing inbox workflow. Verify live state separately when a claim depends on deployment.

Rollback is **scope-specific**. For the heading-parser migration, first stop only `qdrant-memory.timer` and `.path`, wait until the service is inactive, and use the protected prewrite snapshot and exact manifests in the November 24 change record to restore only reviewed changed/deleted IDs, including original vectors, through an isolated Qdrant restore; do not roll back unrelated points or the four preserved `ops` records. Revert indexer source to public `8ae7a01` only if compatible with the restored point state, then resume the writer and verify origin counts and MCP retrieval. For the independent Hermes compaction integration, the preceding public Git revision restores its previous `qdrant-memory.service` and MCP source; preserve the SQLite database and private checkpoint. Any `hermes_session` removal requires explicit origin/ID verification, never collection-wide pruning.
## Scheduled Ops indexing and the Tensor queue

On Nexus, the `sync-ops` step in `30-tensor-gpu-embedding.conf` selects the queue-aware Stage 3 indexer with `QDRANT_MEMORY_INDEXERS`. The public `~/ops` checkout supplies the committed Markdown. Embeddings go through the existing Tensor queue and GPU admission checks.

### Hermes audit part 2 — recovery when Tensor is unavailable

**Open requirement.** Nexus must schedule and durably retain pending indexing
when Tensor is rebooting or temporarily unreachable. Resume automatically when
the embedding backend is healthy and the existing GPU policy permits admission,
without waiting for the regular indexing interval. Preserve committed
checkpoints and avoid duplicate jobs or indexed points.

The current Nexus service has `Restart=no`. Its path unit watches the inbox
and Hermes session-close marker. Its timer runs three minutes after Nexus boot
and one hour after the service last became inactive. Neither unit is triggered
by Tensor becoming reachable or by the embedding backend recovering. The
queue-aware writer permits a bounded 900-second result wait, but an SSH error
can end the run sooner. Each unsuccessful run leaves its writer checkpoint
unchanged. If Tensor never acknowledged submission, the next run can
reconcile the retained Nexus source and checkpoint, but no Tensor queue record
is guaranteed to exist.

Tensor durably retains acknowledged embedding batches and deduplicates
resubmissions by operation revision and input digest. Visual standby wakes the
existing Tensor worker for queued items. That hook cannot restart an exited
Nexus writer. A completed Tensor result can therefore still wait for Nexus to
reconcile it. These are source and unit-state findings. No host outage was
induced for this review.

**Narrow follow-up.** Reuse the Nexus scheduler and Tensor FIFO. Persist a
coalesced retry intent on Nexus when the embedding handoff fails, including
before Tensor acknowledges it. Use existing scheduling or health events to
wake the same Nexus service promptly when the backend recovers. Keep Tensor's
existing admission checks and checkpoint fencing. Clear the intent only after
the normal indexing readback succeeds. Verify with controlled transport
failures before acknowledgement and after acknowledgement but before result
collection. In each case, confirm autonomous recovery before the hourly tick,
one logical queue job and one indexed point per input, and deferral while GPU
admission denies work. Acceptance does not require rebooting Tensor.

## Local intelligence scope

The existing coordinator MCP interface remains available for direct
\`knowledge_search\` and exact \`knowledge_read\`. The Context Efficiency
plugin uses the same read-only server and embedding FIFO with a narrow
\`scope\` request and a maximum of three passages. Scope fixes the origin
to the public Ops index, requires a task project and supports literal
host and component facets. Where the index lacks authoritative facet
metadata, the adapter checks the supplied literals in Git-verified paths,
headings or passage text. Other projects have matches only where a public
Ops document covers them. Private indexed conversations, sessions,
inbox entries and external snapshots are outside this scope.

Current passages must match the fetched public Git ref and exact indexed
lines. Knowledge recovery may also return matching \`docs/changes\`
passages with historical provenance. The worker sees only the selected
passages, source revisions and point IDs. Documented behavior and historical
observations can guide a live check. An empty or unavailable lookup
returns a coverage gap and the tool can continue from approved sources.
The scoped records array is present on successful scoped searches.
Retrieval errors use the shared status, fallback and retry fields.

## Continuous feature memory

The default coordinator searches the existing collection before investigating
an existing project or infrastructure. Unfiltered current-mode search can
return Ops documents and `hermes_atomic` feature excerpts. It rechecks the
excerpt against the published Ops ref. An unavailable Tensor or Git ref
returns an explicit status and the coordinator falls back to targeted Git.
The only verified embedding space is the existing Tensor Qwen3 8B FP16
model at 4,096 dimensions.

The default profile's lifecycle observer stages published public Git
references on a completed investigation or immediately before normal local
compaction. It excludes tool output and reasoning, stores no transcript,
and wakes the existing Nexus path unit. The existing hourly timer reconciles
missed events. The scheduled atomic lane selects explicit verified bullets. An explicit
unfinished status stays distinct from completed work. Historical reports
remain available through `origins=["hermes_atomic"]` while current mode
uses current documents and tracked implementation sources.

The existing Qdrant service reconciles private mode-0600 requests using the
Nexus Tensor broker. A request survives an unreachable Tensor without
blocking the Hermes turn. Repeated work keeps deterministic point and
embedding IDs. A writer completion requires a Qdrant acknowledgement,
exact point readback, and focused vector retrieval. These checks do not prove
that a fresh user query will rank the source in its first three results.
Deterministic lifecycle capture uses the published blob, not the original
query. A source-only receipt for a legacy request is not a replay of a query.
The public Ops report cursor follows new or changed dated `docs/changes/`
reports and current documents containing explicit verified evidence.
Use `qdrant-memory.py queue-report PATH` inside the default Hermes runtime
to submit an exact published Ops source for reconciliation.

### Lookup and embedding activity

See [shortcut and recovery checks](hermes-memory-gap-recovery.md) for verified behavior.

The lookup rule is a coordinator instruction, not a universal interception of
every tool. The installed pre-tool context identifies a turn but does not
provide a trusted registered-project binding. Do not infer it from the cwd.
A candidate or a citation does not by itself establish answer correctness.

Open the executing host's local profile and look for its UTC daily
`Embeddings` chat: `cortex` on Tensor, `neuron` on Qubit, `Nexus` on the
default profile. The chat appears on activity, not on profile creation.
Reconciliation can recover confirmed Nexus CPU query completions from the
private audit window without repeating inference. These chats contain job
metadata, not model input, vectors or a shared copy of another profile.

### Closing a project retrieval gap

Use [the gap recovery runbook](hermes-memory-gap-recovery.md) to distinguish
missing project knowledge, stale or poorly ranked results, and an unavailable
search. The Git-backed writer handles current evidence without Gemini; the
existing Ops document index still supplies scoped local intelligence.

The recurring audit inventories each origin and batches Hydrogen High
reviews of eligible public evidence. An operator can supersede an exact
ID when Git proves the replacement. The audit keeps the original point
and vector as history, writes an exact protected preimage, and marks the
verified obsolete payload. Current-mode search continues to validate
current Git before using any indexed copy. See the dated rollout record for
the initial coverage, remaining review, and targeted rollback.
