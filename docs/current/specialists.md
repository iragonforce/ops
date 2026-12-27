# Hermes specialist pilot

Embedding status profiles are not delegates. See [routes](hermes-qdrant-memory.md).

The Nexus coordinator runs the patched Hermes v0.23.6 image with
`openai-codex/gpt-6-sol` as default. Native analyst dispatch restrictions
passed the offline CLI and TUI tests. Advanced Delegation is active
with only `tensor-analyst` in its allowlist. Native Hermes recovered
cited Qwen output from the isolated worker's FIFO. Ordinary coordinator
sessions exercised successful Tensor delegation and independent fallback.
The eligible Antigravity route reached Gemini Hydrogen, which returned
HTTP 429 during the native delegation check and remains disabled. See the
[upgrade record](../changes/2026-12-03-hermes-native-delegation-rehearsal.md),
[Tensor handoff](../changes/2026-12-03-tensor-worker-queue-handoff.md),
[Tensor activation and rollback](../changes/2026-12-04-hermes-tensor-delegation.md),
[Gemini result](../changes/2026-12-03-hermes-gemini-analyst.md) and
[remaining acceptance checks](../plans/hermes-native-delegation-acceptance.md).

The ordinary coordinator uses bounded terminal evidence and can continue
from a [published Ops milestone](hermes-git-context-handoff.md) in the same
session. The existing
[native Kanban completion path](../changes/2026-12-04-hermes-context-efficiency.md)
remains available for board-tracked work.

For an approved source snapshot, the existing Tensor analyst can delegate the
source read to the isolated worker. The coordinator sends a question and
selectors with the snapshot ID and full Git revision. The worker validates
paths and file digests, packs bounded numbered excerpts, and returns cited
findings and coverage gaps. Source receipt metadata stays in worker-private
state. The existing excerpt route and `Recover Tensor job <UUID>` remain
available. See [the handoff manual](../../man/nexus/hermes-tensor-handoff.1).
Snapshots are operator-staged from reviewed Git files into the worker's
read-only adapter mount, without repository metadata or host credentials.

Nexus deployed the source-reference adapter, worker handoff and coordinator
instructions from `00bde91`. Only the Tensor route description changed in
the live coordinator config. The existing gateway plugin reload rewired
five adapters. The worker reload changed only the dedicated Unix handoff.
The live path rejected a wrong revision before inference. The approved
`craftcontrol-panel` snapshot contains five exact public files from
`1aca9ee4fd09cd6108dc9946c061e4706185d958`. A live request produced a
source-bound receipt, and a fresh provider process recovered the same
pending job. It was cancelled unclaimed. Completed-result and citation
recovery passed in the isolated test. Live Qwen completion remained blocked
by the NVIDIA kernel module/userspace mismatch during cohort entry 3.

On December 6, a full Tensor upgrade (48 packages) and reboot resolved
that mismatch. The selected kernel stayed
`7.2.15-arch1-1-thunderbolt-fix`. The loaded NVIDIA module and NVML agreed
on driver build `620.85.02`, and `nvidia-smi` detected the RTX 5070.

The live source-reference probe initially waited for standby GPU
ownership. After the managed wallpaper service drained and guarded
reclamation cleared desktop clients, the older embedding batch at FIFO
162 completed before the Qwen request at 166. Each ran once. A fresh
provider process recovered the original receipt
`af782ac2-536e-4867-9f4c-ec65bf0f3cfa`. It returned two independently
verified citations, three unrepresented snapshot files, and 617 prompt
and 63 completion tokens. The result correctly described the
`backup.manage` checks and the lack of live restore evidence.
Afterward the broker had zero connections, the GPU had zero leases,
llama.cpp was inactive, and Hyprland reported both displays awake.

The first cohort task needed one direct lookup. Entry 2 did its evidence
collection directly before source references were available. Entry 3 made
direct file reads even though the Tensor profile advertised approved
snapshots. The top-level `delegate_task` description still required all
excerpts. The image patch now tells the coordinator to use a pinned
request with empty context when the profile supports source references
and to supply bounded excerpts otherwise. Nexus rolled out `ae12c09`
on image `sha256:f6de8b25c2877f100e51b685145dfc62a4fe1d2fb0b4175b970ca00878599810`
after a native gateway drain. For image rollback, restore the Compose
tag from `localhost/hermes-agent:v0.23.6-tools-1-before-ae12c09` and
recreate only the coordinator after another drain.

A fresh ordinary CLI session chose the approved snapshot route with
empty excerpt context. Tensor was in USER, so the receipt stayed
pending and the coordinator completed the review directly. That
verifies automatic route selection and fallback. Tensor later ran that
receipt through the existing FIFO. All three attempts reached its
256-token cap and the broker saved no answer. The revised source path
passed a supervised live check with bounded JSON and explicit source
ranges. Ordinary use of the completed findings and the matched fourth
cohort entry remain open. See
[the measured acceptance run](../reliability.md#automatic-route-selection-gate--2026-12-06).

For rollback, restore the three owned deployed files and the Tensor route
description from `4ad12d2` using guarded deployment and the same reloads.
Retain the approved snapshot, receipts, Qdrant state and existing Tensor
queue so any already accepted work stays recoverable.

## Coordinator local intelligence

The ordinary coordinator offers the native \`local_intelligence\` tool through
the existing Context Efficiency plugin. Its four operations share the
same approved evidence reader, isolated Tensor transport, FIFO and durable
receipt handling.

| Operation | Evidence and result |
| --- | --- |
| \`knowledge\` | Scoped Qdrant retrieval, approved public Git references, historical decisions and coverage gaps |
| \`analyze\` | Patterns, errors and qualified explanations from Git, snapshots or approved evidence files |
| \`draft\` | A small cited script, test, function or configuration proposal for coordinator review |
| \`verify\` | Cited before/after differences and missing checks against explicit acceptance criteria |

Supply the question, project and optional host or component facet. For
explicit Git sources, list the repo-relative paths and use a literal anchor
or numbered range when useful. Default Ops evidence uses the latest
fetched public ref. Explicit historical revisions must be ancestors of
that ref. Other projects can use an operator-staged approved snapshot, a
full revision and selectors. The coordinator does not need the file
bodies or Qdrant excerpts before calling the tool. For a check that takes
a single deterministic command, use the direct tool.

Approved logs, test output or metrics can be staged as private regular
files below \`/opt/data/runtime/local-intelligence/evidence\` by the
coordinator. Set file permissions to `0600` after staging, including
when the parent has a default ACL. Supply the basename and SHA-256, and
mark explicit before and after selectors when comparing. The adapter runs no collection
command, reads no arbitrary path and refuses symlinks, credential-like
material and oversized files. A source reference has the public Git
revision and line ranges, the snapshot reference, or the artifact
digest and line range. Qdrant results also give the exact point ID.
Keep original artifact files private so the coordinator can independently
read the cited lines, and remove task-specific captures after their
retention is no longer needed.

Tensor receives a bounded, quoted evidence packet and a tool-free model
request. Results identify their sources, coverage gaps and local token
usage. Verify consequential findings against the exact Git, point or
artifact references and check live behavior when required. Proposed
artifacts require coordinator review and execution. A pending receipt
can be recovered using the same operation and \`job_id\` without a new
submission. The ordinary wait for a pending job is ten seconds and the
inference polling deadline is 65 seconds. Qdrant has its own 29.5-second
deadline. Continue with targeted direct evidence on timeout or refusal.
Native \`delegate_task\` remains available for larger independent work.

See the [deployment and acceptance record](../changes/2026-12-07-hermes-local-intelligence.md)
and [Qdrant scope rules](hermes-qdrant-memory.md#local-intelligence-scope).

## Production acceptance — 2026-12-01

Native board `hermes-reliability-closeout` tracks parent `t_61ee3491`. The bounded pilot cards are `t_3e1e45ce` (implement and commit a read-only `ops-readiness` help improvement), `t_d7aa9589` (recover the Git handoff in a fresh worker and verify after one recoverable error), and `t_d60b7760` (verify the chain). The production cards track coordinator acceptance. Worker execution runs on a disposable board with equivalent dependencies. The earlier `hermes-execution-pilot` used supervised handoffs. A separate offline test exercised native dispatch, a standalone Git commit and task completion at UID 28081; it used a fixture in place of model inference.

The production dispatcher runs profiles under the coordinator's UID. Keep its SSH credentials and private state out of workers. On December 2, the disposable worker passed native card `t_874ab407` using the socket-activated Tensor broker at `a2b544f`. The worker used a separate SSH identity and tool calls in its own checkout. The coordinator verified fixture commit `ff68a45222d2aa9a8420e533388b20a3de4f4102` and the card result. The broker reused the existing GPU lease and shut down llama.cpp before releasing it. Shells, forwarding, file transfer, raw inference endpoints and the desktop systemd bus were denied to the worker. The production board stayed outside the disposable container.

The three linked cards completed on the isolated board. A committed the one-line help edit at `6c7204356b413b091cc17facf6f87de915ed7bfe`. B used a fresh worker session, recovered from a stale checkout path (exit 128), and reproduced the fixture exits 0 and 2. C independently confirmed the same revision and a clean checkout. The coordinator corrected A's tool scope, test fixture and handoff, so the chain provides supervised continuation evidence. The fixture commits are retained in the Nexus-local `codex/tensor-native-worker-evidence` branch.

The subsequent clean run used isolated board `clean-reliability-closeout`, cards `t_cfa94f1b` → `t_8e7decc9` → `t_ab960523`. Each card completed on its first native run in a different session. A committed the one-line help edit at `4d6d277334b1f01799e9185d6dbb14613f90a6a3` on the predeclared `acceptance-a` ref. B recovered the revision through Git and Kanban after exit 128 at the obsolete checkout, and reproduced fixture exits 0 and 2. C independently checked the matching revision, exact scope and clean checkout. No mid-run task edits, retries or handoff corrections were needed. The clean evidence commit is retained on the Nexus-local `codex/tensor-native-clean-evidence` branch. The production board records the coordinator's acceptance of that isolated result.

## Restricted Tensor production worker

The dedicated `hermes-infer` account on Tensor runs the broker relay as UID 28082. Its password is locked. The root-owned `/var/lib/hermes-infer/.ssh/authorized_keys` authorizes only the dedicated key from Nexus with `restrict` and the exact `hermes-tensor-inference` command. The relay checks the original command and the broker checks the peer UID on `/run/hermes-tensor-inference.sock`. Only the trusted broker uses the GPU owner's desktop bus and service controls. Revoke by removing the dedicated authorized key and stopping the socket after admitted requests finish their normal cleanup. Keep the coordinator's SSH account separate.

Run approved work in a dedicated Nexus container as UID 28081 on the existing Hermes image. Mount its own Hermes state, standalone task checkout, read-only adapter, pinned SSH identity and local UID mapping from `/var/lib/hermes-tensor-worker`. The bounded Qwen handoff shares only its dedicated socket directory with the coordinator. Give the worker a read-only root, zero capabilities, no new privileges and no restart policy. Start only an inert process until the container network namespace has a default-drop IPv4/IPv6 input and output policy. Allow outbound TCP to `192.168.1.3:22` and established replies from that exact address and port. Check the policy in the new namespace after each container start and verify the SSH route before dispatching. Never attach the coordinator's state, production Kanban database, OAuth credentials or Docker socket. Keep the approved execution board in the worker's own state and record independent acceptance on the production board.

Use a 900-second card limit for the bounded worker profile's eight-turn tool loop. The failed 450-second test completed six model calls at 51–91 seconds per call. A seventh kept running on Tensor for another 16 seconds after Kanban timed out the local worker. The adapter now polls the same single-connection broker for confirmed lease and model cleanup before sending chat. The probe runs no model. Busy or interrupted transport uses the existing Hermes retryable provider path and the broker rechecks GPU admission before every completion. A relay waits up to 645 seconds and its SSH client up to 655 seconds, covering the broker's 540-second maximum runtime and 100-second stop window. A failed cleanup keeps the existing durable lease and denies new inference.

On December 2, 2026, the interrupted worker recovered its original documentation edit into `bb063c2`. The coordinator verified that commit independently. The original card reached its iteration limit after committing and before acknowledging completion. The separate clean board `tensor-production-timing-acceptance` completed `t_8749a019` → `t_d5e08c6d` → `t_1d4a6fe6` in three distinct worker sessions without mid-run coordinator changes. A committed the revocation procedure at `69f3151d56112835742b7b168fafa97c51404afb`. B recovered the SHA from the pinned checkout because A's summary omitted it. B and C recorded the verified SHA. The coordinator checked the commit and the 15 serial llama.cpp lifecycles, then confirmed the model stopped and zero leases remained. Production dispatch stays limited to approved isolated boards.

The existing Nexus handoff persists durable GPU submissions and result receipts
in the isolated worker's protected state. Its supervised process retries
delivery over the restricted Tensor identity when reachability and IDLE
return. Qwen source tasks, embeddings, VoxCPM2 and GPU PDF jobs enter the
same Tensor FIFO. Existing synchronous interactive callers can fall back
when Tensor is unreachable or in USER.
[Offline GPU handoff](../changes/2026-12-07-tensor-offline-gpu-handoff.md)

## Current deployment status — 2026-11-08

The owner subsequently selected Nexus Hermes native Kanban
to replace Paperclip. Paperclip and its relays have been retired;
the main Hermes dashboard and Authentik integration are verified.
The redundant Nexus Qwen Hermes container was removed, while
Tensor's independent native Hermes and local Ollama inference
were verified.

The November 7 specialist pilot below is retained as historical
evidence. The Codex provider responding successfully does not
establish that the Codex CLI is installed inside Hermes, that a
Codex worker lane is configured, or that autonomous specialist
execution has passed its remaining acceptance criteria.
Keep the pilot board archived. No new production specialist
execution is authorized by this documentation change.

## Archived pilot evidence — 2026-11-07

Verified 2026-11-07 against installed Hermes v0.21.6 (2026.9.24), upstream `a28a5d03`, and Paperclip server 0.3.1 in `blinkwired/paperclip-paused-guard:20261103-v1`. No software was upgraded.

At the time of this pilot, Paperclip was the production task authority. Hermes board `infra-pilot` completed a bounded evaluation and is now archived. The owner subsequently instructed that only Codex and its agents continue this project; do not invoke Hermes workers or resume this board without a new instruction. The existing Nexus default profile remains Coordinator; only `devops` and `research` were added. No Network, Git or Designer profiles were created. Tensor and the separate Nexus Qwen instance were still present at pilot time.

## Installed capability comparison

| Requirement | Hermes evidence and limit | Existing Paperclip comparison |
| --- | --- | --- |
| Persistent isolation | Native profile homes hold separate config, memory and session databases. Root OAuth fallback avoids copying grants. Isolation is application state separation, not an OS security boundary. | Existing adapter/agent identities support separate workers; host-oriented roles can remain during evaluation. |
| Task management | Native boards, dependency graph, run records, comments and structured results exist in this build. | Existing issues, activity and heartbeat-run records already provide this. |
| Automatic routing | Installed `kanban_decompose.py` routes triage children using profile descriptions; existing coordinator config enables decomposition. Pilot uses explicit bounded assignments; automatic decomposition is not yet acceptance-tested. | Existing agents/adapter routing remain available; owner reports organizational friction. |
| Independent execution | Existing gateway spawns `hermes -p <assignee> chat` workers with profile scope and pinned board/workspace. No additional gateway or daemon is needed. | Existing Hermes relays and native adapter registry remain intact. |
| Handoffs | Parent dependencies and native run summaries carry results to downstream workers. | Existing issue/context and activity mechanisms remain intact. |
| Visibility | Native task status, attempts, heartbeat, worker logs, errors, runtime caps and retry limits are implemented. | Existing heartbeat, issue and activity records remain the production history. |
| Shared knowledge | Both profiles read `/opt/data/workspace/ops`; personal memory and session search stay profile-local. | Shared Git can also serve existing Paperclip workers. No archive migration required. |
| Low friction | Ready cards can execute without a company hierarchy or board-approval workflow. Tool approvals and authorization boundaries still apply. | Installed server includes companies, approvals and agent-reporting structures; current policy was not changed. |
| Recovery | Native block/unblock, reclaim, runtime timeout and retry circuit breakers exist. A blocked pilot card was explicitly unblocked and dispatched. Process-crash recovery remains untested. | Installed heartbeat/cancellation/recovery code exists; no disruptive recovery exercise performed. |
| Codex implementation | Git-based handoff already works. Native worker-lane extension contracts exist, but this container has no Codex executable or configured Codex lane. Do not claim direct Codex worker integration. | Installed registry has `codex_local`, `hermes_local` and `hermes_gateway` adapters. Preserve this working option. |

Evidence: installed `/opt/hermes/hermes_cli/{profiles,kanban_db,kanban_db_dispatch,kanban_decompose}.py`, `gateway/kanban_watchers_dispatcher.py`, `model_tools.py`, `toolsets.py`; Paperclip `/app/server/src/routes/{agents,approvals}.ts` and `adapters/registry.ts`. An unauthenticated Paperclip companies request returned 403; no auth policy was bypassed, and live per-agent settings are not claimed revalidated.

Upstream references: [profiles](https://hermes-agent.nousresearch.com/docs/user-guide/profiles/), [Kanban](https://hermes-agent.nousresearch.com/docs/user-guide/features/kanban), [worker lanes](https://hermes-agent.nousresearch.com/docs/user-guide/features/kanban-worker-lanes). Installed behavior takes precedence over current website claims.

## Pilot boundaries and ownership

Non-secret profile source: `shared/hermes/pilot/{devops,research}`. Live homes: `/opt/data/profiles/{devops,research}` inside main Hermes, backed by `/srv/containers/data/hermes/data/profiles` on Nexus. `MEMORY.md` in source is an initial retrieval pointer, deployed to `memories/MEMORY.md`; future learned memory and sessions are private runtime state, never a synchronization target.

The minimal standard profile layout was published atomically and recognized by native profile discovery. Native profile-create also registers a dormant gateway; that unnecessary service registration was avoided. CLI worker bootstrap subsequently seeded its one native essential `autonomous-ai-agents/hermes-agent` skill in each profile despite the no-bundled-skills marker; this is observed native behavior, not a new custom skill. Each new profile has its own empty mode-600 `.env`, no copied auth or channels, no MCP definitions, the native no-bundled-skills marker and the one bootstrap-seeded essential skill. `AGENTS.md` links to the shared checkout. No gateway service was registered. Existing multiplexing is disabled.

The pilot uses the existing model/provider (`gpt-6-sol`, `openai-codex`), 12 tool turns, 240-second task caps and a one-failure circuit breaker. Specialist CLI tools are limited to file, native memory/session search and Kanban. The file toolset includes writes: read-only pilot behavior is an instruction boundary, not a filesystem sandbox. Coordinator retains its existing configuration and receives an explicitly read-only task.

Active native board storage was `/opt/data/kanban/boards/infra-pilot`; archived history is `/opt/data/kanban/boards/_archived/infra-pilot-1794056283`. Default board and sticky profile remain unchanged. The existing gateway discovers all boards, so ready pilot cards are real runnable work. Do not add unbounded tasks or production intake to this board. No new service, timer, database framework, custom retrieval or orchestration integration was introduced.

## Acceptance and next decision

Pilot cards: DevOps `t_0c971c71` → Research `t_9b81ea31` → Coordinator `t_080ad7b1`. Results and actual checks belong in `docs/changes/2026-11-07-specialist-pilot.md`.

Replacement is **not approved by setup alone**. Before choosing Hermes as the sole production task system, require the complete native handoff chain, accurate evidence and rollback retrieval, visible failed/interrupted-task recovery, one bounded automatic-routing task, and an agreed working Codex handoff. Then evaluate the next ten real tasks using `docs/reliability.md`. No claim of improved long-term reliability follows from a single demonstration.

If those gates pass, route new work to one selected authority, retain Paperclip history read-only, and retire redundant host agents only in a separate targeted change. Do not activate parallel production intake or remove local-model experiments.

## Targeted rollback

Stop adding pilot work. Inspect native `hermes kanban --board infra-pilot list` and `runs` first; never archive or move state while a worker is active. All three pilot cards are terminal and the board has already been archived with native `remove_board(archive=True)`, preserving its history. Leave default/Paperclip routing untouched. Preserve the two profile homes outside active `profiles/` if retiring them, after checking no profile worker remains; do not copy or restore the main runtime database or root OAuth. The source and seeded files can be recovered from the commit introducing this document. Review live diffs before replacing config; never overwrite learned memory with its initial seed.

Known pre-existing warning: the installed CLI reports that its Docker-managed venv is out of sync with `uv.lock`. Do not auto-update or rebuild it as part of this pilot. Actual worker outcomes determine whether it blocks this use case.
