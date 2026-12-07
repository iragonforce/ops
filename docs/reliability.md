# Measuring reliability without another telemetry service

Use the existing dated change records for the next ten real infrastructure tasks. Do not fabricate a completed cohort from configuration checks. Use the existing `skill-usage` report for observed skill loads; those counts are neither usefulness nor token savings.

For each task record: objective, matching evidence reused, new investigation commands, elapsed active time when observed, input/output tokens if the runtime supplies them, scope additions, changed assets, checks, regressions/rollbacks, and whether the next task found the result without rediscovery. Missing measures stay unknown.

Acceptance for the ten-task cohort:

- 10/10 tasks have objective, affected host, verification, change record and commit linkage.
- 0 secrets in Git, unsolicited skills, new management services or out-of-scope changes.
- 10/10 consequential changes have a usable rollback recorded before deployment.
- At least 9/10 follow-up recall checks find the relevant verified record within three searches.
- Repeated investigation commands decrease relative to the first three comparable tasks; report counts, not an invented percentage target across incomparable tasks.
- Report every regression and rollback. A target of zero is not proof of zero without observed tasks.

Immediate recall checks cover: each host's role/runtime; Nexus Hermes state location; Git source location; legacy sync hazards; backup restoration path; native imported-session provenance; native search availability; MCP duplication policy; and the newest change record. Verify exact paths and source IDs, without sending an LLM task that could execute old instructions.

## Redesign closeout — 2026-12-02

Acceptance for parent `t_61ee3491` on `hermes-reliability-closeout` is based on the scoped checks below. The isolated three-card run used the existing Tensor broker and a predeclared Git ref and read-only fixture. Each card completed once in a fresh native worker session. The coordinator verified each predecessor before the next dispatch. The worker checkout and production board stayed separate. See [native worker acceptance](current/specialists.md).

| Original requirement | Functional acceptance | Evidence and deferred work |
| --- | --- | --- |
| Multi-stage project completion and blocker handling | Passed | A, B and C completed in dependency order without worker corrections. B recovered from a real Git exit 128 at the missing checkout and completed its verification. |
| Reduced backups and testing | Passed | Reconstructed and hash-checked the targeted rollback from Git. Scoped launcher, monitoring and worker checks reused existing tooling. No persistent backup or test harness was added for this run. |
| Context compaction, recovery and durable handoffs | Passed | Earlier compaction and rendered context checks passed. The clean run used three distinct sessions and recovered the result through native Kanban and the pinned Git ref. |
| Concise reporting and owner escalation | Passed | Native typed `NEED INPUT` recorded genuine authorization gates. Verified outcomes, blockers and revisions are tied to existing cards and documentation. |
| Relevant instructions, skills and plugins | Passed | The scoped Ops launcher and context measurements verified the shorter effective instructions. Existing plugin and skill boundaries held. The closed-chat provider path passed on Hydrogen. |
| Local model usage and token efficiency | Passed for local execution | Tensor one-shot delegation and isolated native tool calling passed with shared GPU admission. Compact verification used 52.42% fewer Nexus tokens in the measured comparison. End-to-end savings remain unestablished. |
| Historical Codex knowledge | Passed within the approved sample | Three existing imports resolved in native search. The verified Tensor outcome was reconciled in Git where needed. Broad recall improvements and bulk archive import are deferred. |
| Repository structure and Git conventions | Passed | Guarded publication, task-specific checkout, targeted rollback and Git handoff checks passed. Private history and the unrelated Nexus SSH edit were preserved. |
| Checkmk incident enrichment | Passed for the live base integration | Checkmk monitored Tensor Ollama and the internal enrichment workflow handled separate problem, duplicate and recovery deliveries. A real outage and recovery remain outside the synthetic acceptance evidence. |
| n8n integration and Git-backed outcomes | Passed for the published workflow and Git retrieval | Existing workflow delivery and source-linked Qdrant retrieval passed. The enhanced diagnostic workflow had passed isolated replay at redesign closeout. Its later production publication is recorded below. |

The authenticated publication was originally pending under a separate card.
The ten-task trend cohort is outside the redesign closeout. Unattended
production dispatch, inference changes and GPU scheduler redesign remain
outside the acceptance.

## Bounded readiness recall sample — 2026-12-02

The three existing Codex import-ledger entries resolved by exact link in
native Hermes session search. The ledger retained original-source digests and
the matching native session IDs. No transcript was exposed or reimported.

The active knowledge bridge returned the completed Git-backed indexing record
from exact point `74495fed-479e-5cc3-a874-02bafe513c12`. Its passage is
labelled as an indexed copy, and the cited change record exists in Git.
The sampled historical summary returned its parent and compaction lineage with
historical-unverified authority. The bridge's Git verifier accepted a current
START-HERE excerpt at its local published ref `287ed8c`. That file was identical
at the reviewed public revision `0566dd3`. An exact historical read and a
current Git-verified passage carry different authority. This sample used no
reindexing or archive-wide recall audit.

## Production-readiness cohort intake — 2026-12-02

Authenticated n8n publication `t_855f7c62` cleared the final prerequisite
for `t_7ffb06a7`. Readiness and the approved isolated boards contained no
eligible, unstarted real infrastructure tasks at intake. The existing worker
cards are acceptance fixtures or earlier interrupted runs. The remaining
finance cards are outside this scope. There were zero enrolled cohort tasks
and no matched end-to-end Codex token samples at this checkpoint. The earlier
52.42% result measures the verification stage. The publication readback is
gate evidence. Use the next approved real task for cohort entry 1 and keep
absent runtime measurements unknown. [n8n publication](changes/2026-12-02-n8n-tensor-enrichment-publication.md)

## Cohort entry 1 — Minecraft/CraftControl backup readiness, 2026-12-06

Read-only Nexus timer and journal evidence closed the outstanding scheduled-firing check. Both fresh GPT-6 Sol sessions received the same evidence and two public Git sources pinned to `4118241`. Independent readback verified all four criteria: scheduled execution, staged panel and frontend validation status, restore and gameplay boundaries, and the next owner decision. The ordinary Hermes CLI used one terminal tool result for its Git reads and retained final verification. Direct Codex issued three successful commands. Neither run required a correction or retry. Hermes chose direct Git work, so there were zero Tensor jobs, local tokens, delegation overhead or worker failures in this sample. [Backup follow-up](changes/2026-12-04-minecraft-coordinated-backups.md#scheduled-follow-up--2026-12-06)

| Run | Wall time | Uncached input | Cache reads | Cache writes | Output | Total input and output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary Hermes | 27.96 s | 15,846 | 20,224 | 0 | 789 | 36,859 |
| Direct Codex | 29.79 s | 13,653 | 99,072 | 0 | 1,188 | 113,913 |
| Fresh Hermes Kanban continuation | 27.10 s | 28,182 | 66,688 | 0 | 375 | 95,245 |

The fresh Hermes session read handoff `t_7ffb06a7`, recovered the verified gate and owner decision, and repeated no Git or host checks. Its one Kanban read followed tool discovery and a skill lookup. Including this extra continuation, the two Hermes sessions used 132,104 tokens in 55.06 seconds. The matched initial Hermes turn reported 67.64% fewer total tokens including cache reads, and 2,193 more uncached input tokens. The visible Codex session window rose from 12% to 14% after Hermes and to 16% after the direct run, while the weekly window displayed 2% through both. The shared, rounded account counters do not establish allowance savings. No production deployment or privileged restore was attempted.

## Cohort entry 2 — CraftControl Docker fallback audit, 2026-12-06

The two read-only GPT-6 Sol arms used seven byte-identical public inputs at CraftControl `ffbce19` and Ops `2c4626c`, with the same observation that the local Node image was absent. Both passed the launcher, cache and receipt, fixture-coverage, and safe-acceptance checks. Hermes proposed a separate offline negative test. The independent review reduced the real acceptance procedure to one default run, which already starts offline. Neither arm ran Docker or npm, retried work, or changed production. [Audit and remaining acceptance](changes/2026-12-05-hermes-git-handoff-and-craftcontrol-validation.md#craftcontrol)

| Run | Wall time | Uncached input | Cache reads | Cache writes | Output | Reasoning within output | Total input and output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary Hermes | 46.49 s | 11,668 | 85,760 | 0 | 1,471 | 257 | 98,899 |
| Direct Codex | 33.63 s | 20,582 | 55,040 | 0 | 1,521 | 545 | 77,143 |

Hermes made five model requests and retained 33,642 bytes across 16 file-tool results, including nine directory listings. Codex returned 31,545 command-output bytes from one listing and seven reads. Each arm read each file once. Neither queried Qdrant in this comparison. Returned evidence bytes are a context-growth proxy. Exact rendered per-request context sizes were unavailable. One independent source and citation review covered both briefs, including a four-check cross-check. No new host probe was needed for that review.

The installer-fixture analysis fit the bounded tool-free analyst route. The route was enabled, and its installed schema requires the model to invoke delegation and supply relevant excerpts. The ordinary session only read files. It issued no delegate call or Tensor job, so local inference and dispatch coordination were zero. The coordinator's private routing rationale was unavailable, and GPU admission was never attempted. The direct path passed the output checks. Automatic offloading on suitable real work remains unverified.

Hermes used 43.31% fewer uncached input tokens and 28.20% more total tokens with cache reads included. Visible session quota read 31%, 33% and 36% before, between and after the two arms. Weekly quota read 5%, 5% and 6%. Rounded account counters and uncontrolled cache and account activity leave allowance savings inconclusive.

## Cohort entry 3 — CraftControl staged-panel readiness, 2026-12-06

Both fresh GPT-6 Sol arms received the same eight byte-verified input files, pinned to the CraftControl fork at `1aca9ee4fd09cd6108dc9946c061e4706185d958` and Ops at `4ad12d2`. Independent source checks verified both owners-only GET routes and their permission, the five mocked handler cases and four browser cases, and the separate deployment and restore boundaries. The useful outcome is a cited no-go for production rollout and a short disposable-environment validation checklist. Neither arm ran the staged tests, deployed the panel or performed restore work.

| Run | Wall time | Uncached input | Cache reads | Cache writes | Output | Reasoning within output | Total input and output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary Hermes | 36.40 s | 21,991 | 41,856 | 0 | 1,267 | 185 | 65,114 |
| Direct Codex | 38.58 s | 19,192 | 106,112 | 0 | 1,772 | 343 | 127,076 |

The ordinary prompt named the task and snapshot without choosing a route. Despite the deployed source-reference handoff, Hermes read the source directly. There was one repeated, narrower server-test read. Three model requests and ten file-tool results carried 32,998 evidence bytes. Codex used ten successful commands with 33,005 result bytes. Neither queried Qdrant or made a local-model call. No frontier model prepared the source files or checked the final citations outside the two measured arms. Snapshot preparation was deterministic and not separately timed. Independent verification used one source and citation readback, including a deterministic check of the four gates.

Visible session quota moved 67% → 69% → 72% and weekly quota 10% → 11% → 11% across the two arms. Account activity and rounding were uncontrolled. There is no demonstrated delegation or allowance saving. The separate implementation smoke check produced one source-bound pending receipt, recovered it in a fresh provider process, and cancelled only that job without any inference attempt. It is not counted as ordinary delegation. Tensor was in standby recovery and NVML could not initialize because the active kernel module and installed userspace library versions differed. This is a live inference blocker, not evidence about the reason Hermes chose direct execution. The real-task cohort stays open.

## Automatic route selection gate — 2026-12-06

Nexus rebuilt the existing v0.23.6 image with the `ae12c09` schema patch.
All seven candidate checks passed. Only the coordinator was recreated.
Gateway health, the native schema, Compose mounts and networks, and
the existing session and Kanban counts were verified after cutover.

A fresh default GPT-6 Sol session reviewed the CraftControl panel's
fault responses and missing end-to-end checks. Its prompt named the
approved `craftcontrol-panel` snapshot at
`1aca9ee4fd09cd6108dc9946c061e4706185d958` and left tool and model
selection to Hermes. Hermes inspected the manifest, then submitted
five selectors without excerpt context. The queued receipt
`2b7a21f6-5bcd-45db-b726-62d463ddff0b` (FIFO 186) was recovered
unchanged from a fresh provider process. Tensor stayed in USER and the
receipt was pending with zero attempts. The coordinator used the
direct fallback and read all five files. Independent Git review
verified the browser state transitions, HTTP fault map, fixture
coverage and two proposed disposable checks. No tests, deployment
or restore ran.

| Wall time | Uncached input | Cache reads | Cache writes | Output | Reasoning within output | Total input and output |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 51.83 s | 44,924 | 66,304 | 0 | 1,624 | 442 | 112,852 |

The delegation call took 9.88 seconds. No local inference had run at
the time of the check. The receipt stays queued for normal admission.
Visible session allowance usage moved 19% → 22% and weekly usage
stayed at 19%. The shared, rounded counters and absence of a matched
arm leave savings unmeasured. This gate demonstrates automatic
selection, with the local-result check and matched cohort entry 4
still open.

### Receipt 186 follow-up

Both displays were off in confirmed Tensor visual standby. The native
ownership preflight still refused admission while a Codex desktop
process held a graphics allocation and the managed wallpaper renderers
were suspended. The FIFO had already used its scoped reclaim for this
standby transition. A normal wake request preserved receipt
`2b7a21f6-5bcd-45db-b726-62d463ddff0b` at the FIFO head with zero
attempts. The embedding batch behind it kept its position. No GPU
lease or broker connection was active and llama.cpp was stopped.
Leave the receipt queued until the desktop client releases the GPU.

The ordinary turn began reading source content 5.66 seconds after
receiving the pending receipt. It read all five source files and
finished 23.13 seconds after that receipt. This records direct fallback
timing. Local inference, citation quality, desktop recovery after an
admitted job and consumption before duplicate analysis still need
verification. The cohort stays at 3/10.

### Receipt 186 GPU admission and replay

NVIDIA reported a live 4 MiB graphics context from Codex's separate
Chromium GPU helper. The process held NVIDIA device descriptors and
showed no compute activity in the observed samples. The deployed
ownership check at `d4254cb` compares NVIDIA's live graphics and
compute PIDs with the expected executables. It rejected the helper
even in visual standby. The lease database had no holders.

The existing standby-only reclaim targeted only that helper. Codex
restarted it twice. After the third release, the main Codex process
stayed up and the graphics helper cleared NVIDIA's process list.
The unmodified scheduler acquired the lease, drained the managed
wallpaper renderers and admitted 186 after 1 h 20 min 36.33 s in the
queue. No second receipt was submitted. The 177 existing GPU and
reclaim tests passed, as did 24 tests against the adapter revision
whose digest matched Tensor.

All four stored evidence blocks matched the 120 numbered lines of
the pinned Git snapshot. The auto-generated selectors defaulted to
the first 30 lines per match. They omitted the browser verification
handler, most server verification branches and the relevant server
fixture assertions. The fifth file exceeded the evidence budget.
The receipt recorded those coverage gaps. The ordinary prompt also
allowed a 300-word deliverable while the analyst adapter fixed the
sealed request to 256 generated tokens.

The existing FIFO used its three attempts on the same receipt. Each
evaluated 1,837 prompt tokens and generated all 256 allowed tokens.
llama.cpp measured 24.29 s, 23.86 s and 24.13 s for prompt evaluation
and generation, or 72.29 s total. The broker rejected each response
and stored no answer. A fresh provider recovered the terminal failure
under the original receipt. The source excerpts could be verified
independently. There were no generated findings to accept.

Embedding job 187 completed after 186 reached terminal failure.
The GPU lease returned to normal with zero holders, the inference
broker had zero connections and llama.cpp stopped. The effectiveness
cohort remains at 3/10. This run verifies live admission and receipt
recovery. It leaves autonomous use of verified local findings open.

Normal standby resume restored CPU, GPU and wallpaper state without
restarting Hyprland. Monitor link flaps switched both displays off
again during the transition. A second call to the existing display
wake helper after the standby marker cleared left both outputs awake.
The main Codex process remained unchanged. A later unrelated embedding
job queued in USER and held no lease.

### Structured source handoff repair

Receipt 186 retained the request and generic failure state. The raw
completions and individual finish reasons were discarded by the old
broker. The request asked for up to 300 words and disabled thinking,
but capped total generation at 256 tokens. All three attempts reached
that cap and the broker rejected the replies before persistence. The
record cannot establish how much of the output was visible text.

Nexus and Tensor deployed `27cf5e3`. Source tasks now request a compact
JSON answer at up to 512 generated tokens. The worker validates each
finding's citation labels against the attached evidence and marks
incomplete coverage. Long files need a literal anchor or explicit
line range instead of silently providing the first 30 lines. Excerpt
tasks retain the existing text route and 256-token limit. The broker
records a generation-limit finish as terminal for the same queued
request. Ordinary transient failures retain their existing retry
policy. Legacy source receipts still use their original reader.

One supervised live request used the same approved CraftControl
revision and four explicit ranges. FIFO 192, receipt
`e12ce0f1-152b-4886-8939-a38affffffcb`, queued for 7.30 seconds and
completed on its first attempt with a normal stop. Local inference
took 19.13 seconds and used 1,466 prompt and 203 generated tokens.
The stored response had zero reasoning bytes. Submit-to-result wall
time was 31.33 seconds. A fresh provider recovered the same formatted
result byte for byte. All 67 numbered lines across four evidence
blocks matched the Git objects. The result marked the missing
document and live coverage.

Independent review confirmed the 400/404/422 mapping. The UI writes
the error to the status element and shows a toast on rejection.
It disables and then re-enables the button. The model's wording
assigned the message to the button. Its fixture summary also
understated the assertions about the selected URL, service calls
and response redaction. The cited output was useful with those
corrections. No live restore, CraftControl deployment or matched
cohort task ran. The originally failed receipt remains terminal.

The FIFO drained with zero GPU holders or broker connections.
llama.cpp and the transient worker stopped. The isolated worker
container and its network fence stayed in place. Only the local
handoff process reloaded. Eleven worker protocol, six provider,
169 GPU, nine reclaim and 37 Qdrant tests passed. For rollback,
drain the FIFO and restore the four deployed files from `8f2e063`
under the existing guards. Restore the prior broker before the queue
script and keep all receipts and results. The new adapter is needed
to render a structured receipt after rollback.

This request exercised the corrected source path directly. The
ordinary coordinator's use of completed local findings ahead of
fallback remains unverified. The cohort stays at 3/10.

### Ordinary coordinator consumption check

Two fresh default CLI sessions received the same read-only panel
fixture audit and the same five files pinned to
`1aca9ee4fd09cd6108dc9946c061e4706185d958`. Tensor was in visual
standby with an empty FIFO. Neither session selected the available
Tensor route. Both read all five source files. The first also searched
within the server test file. Both produced usable cited checklists.
Independent readback matched the five Git blobs, all 18 path/range
references and the five sampled behavior, fixture and scope checks.
The first answer's “only when true” describes expected Boolean replies.
The UI itself uses a truthiness check.

| Run | Wall time | Uncached input | Cache reads | Cache writes | Output | Reasoning within output | Source reads | Local tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Existing policy | 39.53 s | 22,537 | 83,200 | 0 | 1,502 | 375 | 5 | 0 |
| Revised policy | 37.11 s | 15,012 | 87,168 | 0 | 1,458 | 440 | 5 | 0 |

Each session made five frontier calls. Tool result time totaled
1.58 s and 0.94 s respectively. Times and success came from native
Hermes result events. The shell wrapper's post-run exit capture failed
on a reserved variable. No local queue delay, inference, receipt lookup
or delegation overhead occurred. An independent deterministic Git and
citation pass took 0.011 s, excluding human review.

In the earlier automatic selection run, the provider returned a
pending receipt after its bounded queue wait. The coordinator began
duplicating the delegated reads 5.66 s later. Pending can mean normal
FIFO delay or GPU admission refusal. The receipt alone cannot identify
which. A running state means the worker has claimed the job. Failed or
unavailable work permits direct fallback. Completed findings still
require a narrow source check and resolution of material coverage gaps.

`e76f72e` clarified the default coordinator policy. Consider an
approved multi-file audit before opening source bodies, do independent
work while the analyst runs, and recover the same receipt once before
duplicating useful pending work. The default loader and native tool
schema exposed that path. The focused rerun still chose direct reads.
No new Qwen job, model service, live lease or broker connection
remained. No production panel or restore operation ran.

The cohort stays at 3/10. Readiness for entry 4 requires an ordinary
session to select and use completed local findings before redundant
reads. Different cache states and zero local activity in the two runs
leave any Codex allowance savings unmeasured.

## Native local intelligence — 2026-12-07

An ordinary Nexus Hermes task selected the new scoped tool to inspect a
real MCP defect and then to review before/after evidence. GPT-6 Sol
corrected a local finding, implemented the change, and verified the
published status and fallback contract. A single direct comparison
showed fewer frontier tokens and a longer assisted turn. Both arms
still read substantial direct evidence. The commissioning retries and
account allowance limitations are in the
[deployment and acceptance record](changes/2026-12-07-hermes-local-intelligence.md).
The earlier cohort stays at 3/10.
