# Nexus Hermes project memory gap recovery

## Decide whether to write

The Nexus coordinator applies this workflow to general questions about Nexus,
Tensor and Qubit, not just changes to the Ops repository. For host-specific
how-to, configuration, troubleshooting and shared workflows, include the host
names and topic in the first lookup and use `iragonforce/ops` when no separate
project owns the answer. Put new durable public-safe host findings in Ops
`docs/current/`; a registered project's own repository still owns its findings
even when its software runs on one of the three hosts. Check volatile live
state on the target when needed, but do not backfill one-off readings.

| Lookup and fallback outcome | Action |
| --- | --- |
| Covered: current evidence answers the material question in the right scope. | No memory write. Verify live state separately if needed. |
| Coverage gap: targeted Git or live checks found a durable public-safe fact not adequately documented. | Correct or add exactly one current source in the owning authorized public repository under `docs/current/`. |
| Coverage gap: adequate published evidence already exists. | Inspect provenance, writer readiness and ranking. Do not add a duplicate. |
| Unavailable: Git, embedding or service failure. | Fall back to targeted Git. Write only if the fallback independently establishes a documentation gap. |

Evaluate the first three passages by evidence coverage and project, branch,
host or version where applicable. Similarity scores rank text; they are not
confidence. Do not publish private observations, session text, credentials,
unsettled plans or unverified claims. Do not write under explicit read-only or
no-publication constraints. Use the direct repository-filtered search for
registered non-Ops projects: scoped local intelligence searches Ops documents.

## Deterministic Ops evidence

- Verified: Nexus Hermes discovers explicit verified bullets in changed public Ops current documents and selects them without Gemini; the deferred-provider and discovery regressions in `shared/tests/test_hermes_atomic_memory.py` verify this path.

Write visible top-level `- Verified: ...` bullets under descriptive headings,
one standalone fact per bullet, naming the source or check and its result.
For a settled decision, state what was decided, why, and the authoritative
source; don't imply implementation without evidence. Replace an obsolete
current fact rather than adding a contradictory one. Keep historical reports
in `docs/changes/` and pending work distinct from verified results. For atomic
extraction use a focused document of at most 24,000 bytes. Examples and
comments do not count as evidence.

### Check complete fact coverage separately from retrieval

- Verified: Nexus selects all eligible verified Markdown bullets, not just the first six. `shared/tests/test_hermes_atomic_memory.py` checks selection and restart across verification pages. `project-coverage` and direct point readback on `iragonforce/tensor` at `bd03d66f554d180a794c589bd1418881957905f0` confirmed 64 of 64 eligible facts after four repairs, including 20 from `docs/current/tensor-desktops-and-audio.md`.
- Verified: Nexus indexes committed Ops Markdown from a dedicated published worktree. The `45-published-docs.conf` service run used `--root` on `runtime/qdrant-published-docs`; readiness rejected a stale revision, and the next clean reconciliation reported zero changed passages.

- Verified: On Nexus a cited answer with no detected discovery returns before investigation capture. `shared/tests/test_qdrant_memory_lifecycle.py` covers this shortcut, and a fresh CLI acceptance lookup cited `docs/current/hermes-memory-gap-recovery.md:43` without a second request after deployment of `08c4ad3`.
- Verified: The Nexus deterministic writer can finish a legacy investigation against explicit published facts without submitting the original query. `shared/tests/test_hermes_atomic_memory.py` exercises restart; live readback matched all seven IDs from the existing publication.

Use `project-coverage --repository OWNER/NAME --revision SHA` on a registered
project tip. Compare eligible, missing and conflicting IDs before reviewing an
explicit repair. Existing selections do not expand retroactively. The writer
checks six records per page and checkpoints only successful pages. A verified
point is not a guarantee that a particular paraphrase ranks in the top three.

## Confirm the backfill

- Verified: The default Nexus Hermes lifecycle hook checks recent diagnostic context on a follow-up even if the follow-up made no new Qdrant lookup. A live Desktop test logged `FOLLOWUP_REVIEW` for the original lookup, published the newly confirmed fact in the confirmation turn, and indexed it without a manual writer start. `FOLLOWUP_REVIEW` alone is not a write. See `docs/changes/2026-12-20-nexus-memory-confirmed-followups.md`.

- Verified: On Nexus, replaying a successful changed-ref Git push result through the installed default-profile `qdrant-session-close` hook woke an idle `qdrant-memory.service` through its existing path unit; `systemctl show` returned a new invocation ID and the loaded `--wait-pending 120` option.
- Verified: The default Nexus Hermes profile requires an eligible new finding to be published before a diagnostic answer. A fresh Desktop session verified and published a previously undocumented `container-restore` behavior with no prompt to save it; the writer indexed `docs/current/nexus-container-recovery.md:8` without a manual start, and a separate session answered from that exact Qdrant point without Git or SSH. See `docs/changes/2026-12-19-nexus-automatic-memory-closeout.md` for the acceptance checks.

1. Publish through the owning repository's authorized Git path. On Nexus the
   default Hermes profile wakes the existing writer when a terminal tool
   reports a successful Git push with a changed ref, or an investigation turn
   completes after a lookup and fallback (including Desktop). This is only a
   wake signal: the writer validates the registered published refs itself.
   On Ops, verify
   the host checkout and `sync-ops` too if scoped search matters. For the host
   preflight run `python3 -B ~/ops/shared/scripts/qdrant-memory.py ops-readiness`.
2. Inspect Qdrant writer counters and the exact point ID. If an adequate Ops
   source predates the cursor, run `python3 -B /opt/data/workspace/ops/shared/scripts/qdrant-memory.py queue-report PATH`
   in the default Nexus Hermes environment and wait for the existing writer.
   A request ID is not proof of indexing, and an indexed point is not proof
   of ranking. Check the existing `qdrant-memory.service` journal for the
   atomic outcome. The writer retries pending embedding receipts every ten
   seconds within a two-minute sleep budget, including the verification job.
   If Tensor is still unavailable, durable work remains pending for the next
   path or timer run. `DISCOVERY_REQUESTED` is a wake, not a verified write.
3. In fresh default Nexus sessions, look up the original question and a
   natural paraphrase with `current=true`, `limit=3` and the owning repository.
   Require a Git-backed passage that answers each question. Verify its exact
   source and Git revision; if either result is weak, inspect the point and
   filters instead of weakening a threshold or adding another copy.

   For a multi-result current lookup explicitly scoped to `iragonforce/ops`, the
   adapter can reserve one result for exact Git-verified atomic evidence. This
   keeps the larger document index from hiding a new fact; it does not change
   its similarity score or make relevance automatic. Scoped document-only and
   other-repository searches keep their existing behavior.

## Audit the pipeline

- Verified: The Nexus `qdrant-memory.py pipeline-log --trace ID` command connects a lookup, writer request, broker job and Qdrant point without displaying query text; the pipeline log tests exercise the trace, redaction and private file modes.

On the Nexus host, read the default Hermes profile's private audit from
inside its container. No provider or Qdrant connection is needed to read it:

```sh
sudo docker exec --user 10000 hermes python3 -B /opt/data/workspace/ops/shared/scripts/qdrant-memory.py pipeline-log --summary --hours 48
sudo docker exec --user 10000 hermes python3 -B /opt/data/workspace/ops/shared/scripts/qdrant-memory.py pipeline-log --trace ID --hours 48
```

Use an actual lookup, request, broker job or Qdrant point ID for `ID`.
`--initialize` enables the audit in the existing memory state directory. The
host location is `/srv/containers/data/hermes/data/state/qdrant-memory/pipeline-audit/`
with mode `0700`, two mode-`0600` log files of approximately 2 MiB each, and no
new services. The displayed date format is `[MM-DD-HH-MM-SS]` in UTC, with an
epoch timestamp in each record for year boundaries and range filtering. The
audit starts at activation and does not replay old session transcripts. It is
best effort: lock contention/I/O failure can omit an event; it does not block
or retry a lookup. No raw query, transcript, command, provider error body, or
embedding payload is copied into the log. To identify query text privately,
match the lookup ID to its MCP result in the existing Hermes session history.

`CANDIDATES` only means the adapter returned passages; `NO_MATCHES` is a
warning. The default-profile direct-lookup observer separately records
recognized discovery tools and `CITED_WITHOUT_FALLBACK` when the completed
answer cites a returned source or point and no such tool followed retrieval.
It is observed citation/use, not a semantic confidence score, a proof that
all facts were answered, or a token-savings estimate. Missing/unclassified
turns do not count as memory use. Scoped MCP calls made by local intelligence
are logged at the lookup layer, but have no direct chat-outcome attribution.
Start with `lookups`, `cited_without_fallback`, `discovery_observed` and
`unresolved_lookup_outcomes` over several ordinary chats; inspect individual
traces rather than interpreting zero events as proof of success.
Use `--since` with an explicit ISO timezone offset to exclude rollout probes
or set a baseline before comparing ordinary chats.

A source reference can be linked to eligible Ops investigation capture.
Autodiscovery and lifecycle capture can make different requests for the same
Git blob; trace joins them by that published source and blob where available.
`PUBLISHED_SOURCE_QUEUED` identifies the revision and request, not necessarily
a new document; `POINT_STORED` is exact readback after an upsert;
`POINT_VERIFIED` is the writer's completion after its retrieval checks.
Only later citations of a uniquely attributable verified point count as
verified point reuses in the retained report. The elapsed time is from
audited request queueing, not the author's Git commit timestamp.

An embedding `WAITING` state is a warning, not proof of a GPU fault or of
Tensor's power mode. `RETRIEVAL_TIMEOUT`, `QDRANT_UNAVAILABLE`, and failed
broker/embedding attempts are errors. An error does not delete a pending
durable request. To join a Nexus broker receipt to the exact Tensor job:

```sh
# Nexus host (not inside the Hermes container)
sudo python3 -B /srv/containers/data/hermes/data/workspace/ops/shared/scripts/qdrant-memory.py pipeline-log --tensor-job BROKER_ID
# Tensor host; substitute the returned tensor_job_id
journalctl -t tensor-gpu -g TENSOR_JOB_ID --no-pager
```

A null Tensor ID means the broker has not obtained a Tensor receipt. Use
`power-state logs` on Tensor for the reason it is not admitting work and
`power-state gpu-jobs --kind embedding_batch` for the durable outcome. The
Nexus audit labels its own observations `[nexus]`, not `[tensor]`.
