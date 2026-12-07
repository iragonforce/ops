# Nexus Hermes local intelligence

Nexus Hermes v0.23.6 exposes the native tool `local_intelligence` with
`knowledge`, `analyze`, `draft`, and `verify` through the existing
Context Efficiency plugin. GPT-6 Sol remains the ordinary coordinator.
It chooses the evidence route, checks consequential claims, controls all
writes and decides final acceptance. Legacy Advanced Delegation and its
pinned snapshot and receipt formats remain available.

The coordinator reads eligible public Git blobs, exact approved worker
snapshots and explicitly staged, digest-bound artifacts. It can use
literal anchors or line ranges without loading the full sources into
the coordinator's context. The existing Qdrant MCP supplies up to three
task-scoped, Git-verified current or historical Ops documents through the
interactive Tensor embedding FIFO. Direct Qdrant search and exact point
read remain available to the coordinator. Qwen receives selected passages
and their references without the MCP connection, repository checkout or
database credentials. Indexed private sessions and unrelated origins are
outside the local search scope.

The worker uses its existing UID-authenticated Unix socket, restricted
SSH relay, durable broker and GPU FIFO. The request has no model tools.
It quotes evidence as data and applies byte, path, credential and citation
checks. Results identify incomplete coverage and require independent review.
There is no separate scheduler, inference service, or queue. See the
[current tool contract](../current/specialists.md#coordinator-local-intelligence).

## Deployment and rollback

Implementation `0d0bd8d`, ordinary route guidance `567097a`, and the
private-key detection correction `8461fe9` were published to
`ops/consolidate`. The initial rollout verified live preimages, used
the exact-target installer, fast-forwarded the coordinator's Git checkout,
and added the single MCP allowlist leaf from
[the configuration overlay](../../shared/hermes/context-efficiency/nexus-overlay.yaml).
The preimage is protected at
`/var/backups/homelab/hermes/native-delegation/config.yaml.before-local-intelligence`.
The gateway used the native external drain with zero active work at cutover
and restarted its supervised gateway process. Only the dedicated worker
handoff process was reloaded. Docker container identities and mounted
session, Kanban and worker state were preserved. No unrelated service or
Minecraft/CraftControl data was changed.

To roll back, drain the gateway and clear in-flight Tensor work through
the normal FIFO. Restore the coordinator's Context Efficiency entry
point, manifest and SOUL from `e029bff` using the guarded installer.
Remove only the added plugin MCP allowlist leaf and keep all other live
settings. Restore the previous Qdrant script through a reviewed Git
revert and fast-forward of the coordinator checkout. The source and
excerpt routes continue to work with the new worker adapter. Retain its
reader while any format-3 receipt needs recovery. After all such receipts
are settled or no longer needed, the isolated worker entry point can
also be restored to `e029bff`. Do not restore old runtime databases.

## Engineering acceptance

The outstanding MCP status-contract defect was real. If the public Ops
Git prerequisite could not be verified, ordinary current search stopped
before embedding but the direct MCP client received a successful `ok`.
The scoped response had `git_unavailable` but still reported success.
The coordinated fix at `8dcc485` uses one structured error path for
both. It preserves the request ID, emits `git_unavailable` with Git
fallback and retry disabled, and stops before embedding or Qdrant.

The benchmark used two fresh ordinary GPT-6 Sol sessions, separate
disposable worktrees and the same public baseline `0d0bd8d`. The task
prompt specified the engineering work and Git anchors and named no
model or local execution route. The direct arm added a direct-evidence
constraint. Both reproduced the defect, changed the status handling
and passed their focused tests. The assisted arm also normalized the
scoped error envelope. The published change uses the same structured
error path as other MCP retrieval failures.

The ordinary arm found `local_intelligence` through native Tool Search
and called `analyze` before opening the source bodies. Tensor found the
missing-ref branch and the relevant regression test fixture. It
conflated the scoped result with direct MCP classification. Codex
checked the cited branch and response assembly, corrected that claim,
wrote the change and the regression, and tested it. The local tool
reported three scoped Qdrant matches and omitted one by evidence budget.
Its result included no private Qdrant origins. The direct MCP separately
returned verified current Ops passages. A fresh worker client recovered
the completed new-format result and a prior legacy result by receipt.

| Arm | Frontier uncached input | Frontier cached input | Frontier output | Frontier total | Local prompt / generation | Turn wall time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary, assisted | 31,804 | 268,544 | 3,571 | 303,919 | 2,014 / 397 | 181.69 s |
| Direct Git and tests | 39,549 | 305,536 | 2,915 | 348,000 | 0 / 0 | 104.27 s |

Cache writes were zero. Session counters include tool discovery,
preparation, analysis, coding, and in-turn verification. The independent
six-case comparison also checked the final source change. The assisted
sample used 12.67% fewer total and 19.58% fewer uncached frontier tokens,
and took 77.42 seconds longer. Tool result events totaled 94.81 seconds
assisted and 31.88 seconds direct, including any overlap between parallel
tools. The assisted session still read the complete fixture and
documentation and most of the bridge code through multiple reads.
File and search results returned about 37 KB to the assisted coordinator
and 30 KB to the direct coordinator. This run did not demonstrate
elimination of repeated source processing.

FIFO 205, receipt `cd7741d4-633f-454b-98d6-3f8848cf9cd6`, finished
on attempt one. Its tool call took 59.79 seconds, including 11.08
seconds for bounded source selection and Qdrant. Embedding FIFO 204
took 10.05 seconds enqueue-to-completion. For chat, the time from
enqueue to llama.cpp service start was 8.02 seconds, including GPU
admission and startup overhead. The journal did not retain a separate
claim timestamp. Prompt evaluation and generation took 36.86 seconds,
and chat enqueue-to-completion was 47.26 seconds. Embedding token
counts are unavailable from the existing bridge.

During commissioning, the first direct attempt reached the shared
Codex limit at 126.41 seconds, after a draft patch and before a final
result. Its persisted usage was 35,359 uncached, 245,632 cached and
2,538 output tokens. The first automatic analysis exposed a
credential-filter false positive on a regex source line. FIFO 203
used 1,407 prompt and 54 generation tokens and returned coverage
gaps, so Codex read the sources directly. The turn took 137.44 seconds
and used 36,111 uncached, 256,512 cached and 2,931 output tokens.
`8461fe9` corrected the filter and retained actual private-key
detection. One CLI invocation in each arm was rejected before a model
call due to gateway CLI flags. These commissioning attempts are
separate from the paired result. The account window reset between
attempts. The provider showed 94% session and 30% weekly before the
initial attempt and 23% session and 35% weekly after the paired work
and follow-up began. Those shared, rounded counters cannot attribute
allowance savings.

## Before/after review and independent checks

A second ordinary prompt asked for release review of two digest-bound
captures of the real fix. The first attempt rejected the evidence
because inherited default ACLs left the files at mode 0664, and Tensor
reviewed the available Qdrant documentation only. The operator corrected
the mode to 0600 without changing the artifacts. `41f016a` now returns
a coverage gap without searching or invoking the model if verification
has no approved comparison evidence.

The ordinary retry chose `verify` before reading the artifacts. FIFO
209, receipt `54a950fb-f881-4a31-8f67-3c7da956a340`, returned
line-linked changes for all three missing-ref requests and stable
results for the three controls. The coordinator used those findings
in its release review and checked the digests, lines and contract
independently. It confirmed ID preservation, the fallback fields
and zero embedding or Qdrant calls. It flagged the removed `records`
field by comparing the captures with the earlier disposable patch.
Independent readback of the published candidate resolved the difference.
Scoped success includes records. Structured retrieval errors use the
common status/fallback/retry envelope. The historical case explicitly
set the published-ref fixture to unavailable and verified zero ref
lookups, one embedding and one query. The six compared cases were
controlled replays. The production smoke used a separate MCP process
with an unavailable Git path and did not interrupt live Git or Qdrant.

| Verification attempt | Frontier uncached input | Frontier cached input | Frontier output | Local prompt / generation | Native tool | Turn wall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ACL-rejected inputs, documentation only | 36,272 | 128,000 | 2,240 | 1,079 / 226 | 41.36 s | 133.22 s |
| Approved before/after artifacts | 18,058 | 147,328 | 2,169 | 1,997 / 369 | 56.86 s | 116.75 s |

The follow-up includes an unmatched verification retry and should not
be added to one arm to infer a comparable allowance difference. It is
additional measured commissioning cost. FIFO 209 ran once. Its
submission-to-llama-start interval was 7.93 seconds, prompt and
generation totaled 34.72 seconds, and enqueue-to-completion was
45.02 seconds. No Qwen job was resubmitted by receipt recovery.

Seven coordinator adapter, 13 worker protocol, and 40 Qdrant tests
passed. Offline checks exercised all four native operation contracts,
including the draft artifact schema, source boundaries, no inference
on rejected evidence and unavailable transport. Live ordinary
execution exercised analysis and verification. Native CLI and cron
toolset resolution included the same tool. No production recurring
run was triggered for this acceptance. FIFO drained without a
pending job or running llama.cpp. The bounded exercise did not
advance the existing ten-task cohort.
