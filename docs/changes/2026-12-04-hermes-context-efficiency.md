# Nexus Hermes context efficiency

The Minecraft trace retained 49 tool outputs into its follow-up and carried
94 by the quota rejection. The largest four terminal outputs accounted for
102 kB of that request. The 77 metered responses establish the volume of work
and repeated context. Allowance savings require a matched metered comparison.

## Implementation

The `context-efficiency` plugin uses the existing Hermes v0.23.6 terminal
result hook and Responses request middleware. It keeps the coordinator's
ordinary session and its complete searchable transcript. It adds no provider,
service, worker, tool, scheduler, or persistent state store.

- Large successful local terminal results return up to 4,000 characters of
  head and tail, a truncation notice, an exact archive path, and numbered
  diagnostic lines when they fit. The original sanitized output is verified
  after writing to the native profile spillover directory with mode 0600.
  The original terminal result stays available when a write fails or the
  result has an error, a tool-generated failure hint, or too many diagnostic
  lines to preserve in the preview. Use `read_file` or `search_files` on the
  indicated path. Native transcript references govern archive retention.
- At a verified, separable milestone, the coordinator makes a standalone
  native Kanban completion with an explicit board and
  `metadata.context_handoff`. The coordinator can use its existing terminal
  tool to run the canonical `hermes kanban --board … complete` command.
  The record carries the objective,
  requirements, decisions, completed operations, outstanding work, the
  linked unassigned next card, full Git commit, and exact repo-relative paths.
  Optional evidence paths refer to private terminal archives. Keep full logs
  out of the card. The native completed run and Git objects are read back.
- When more than 64 KiB of obsolete tool output would carry through, the
  middleware selects a fresh provider request context and cache key. It
  supplies the current request, accepted checkpoint, and all subsequent
  messages with their tool results. The original task remains in the same
  front end. A stale, ambiguous, or incomplete checkpoint leaves normal
  context selection in effect. Native compaction still handles its own
  thresholds. A new turn is unnecessary at the handoff.
- Batch genuinely independent inspections. Reuse pinned evidence while its
  source revision matches. Repeat live-state or post-change verification
  when its acceptance criterion requires a current observation. The
  application schedules no follow-up job and replays no operation.

## Offline acceptance

Run the tests under the pinned v0.23.6 coordinator image using
`docker run --network none`. Mount `shared/hermes/context-efficiency`
read-only at `/fixture-plugin` and the Hermes Compose test directory at
`/fixture-tests`. As UID 10000, use the image Python with
`PYTHONPATH=/opt/hermes:/fixture-tests` and run
`python -B -m unittest -v test_context_efficiency`.

The scripted Responses fixture exercises the native terminal, `read_file`,
Kanban completion and Git retrieval. It compares nine requests on either
side of plugin activation. It verifies the exact error line in the complete
original, one execution of the fixture's consequential operation, one durable
completion, a retained evidence path, the correct port at the pinned commit
despite an uncommitted decoy, and a single session containing both old and new
work. The TUI gateway fixture exercises the same handoff through
`session.create` and `prompt.submit`, using the existing terminal and
Kanban CLI instead of adding the Kanban schemas to the production catalog.

| Compact JSON measurement | Baseline | Optimized |
| --- | ---: | ---: |
| First request with the large terminal result | 64,225 B | 44,817 B |
| First request after the milestone | 152,295 B | 41,247 B |
| All nine scripted requests | 949,248 B | 611,879 B |

The first post-milestone request shrank 73% and the complete fixture shrank
36%. The scripted request count and cited conclusion matched across runs.
Four existing Tensor adapter checks passed in the disposable image. Scoped
checks also confirmed the quota recovery guard still refuses to replay an
effect-capable terminal call and the Qdrant close hook ignores a non-default
home.

## Deployment and rollback

Source revision `0b3af89` was installed in the Nexus default profile.
The existing v0.23.6 gateway loaded the terminal transform alongside the
Photon, Qdrant session-close, and Advanced Delegation plugins while retaining
its process and served profiles. Independent readback verified the installed
source digests, the single config change, gateway health, and five readable
Kanban boards. The Qdrant timer and path units and the Tensor worker remained
active. The no-network gateway rehearsal loaded, disabled, and reloaded the
plugin on the same process. Production verification used no model requests.

Use the default coordinator profile only. The owned plugin directory installs
under `/opt/data/plugins/context-efficiency`. Append only
`context-efficiency` to `plugins.enabled` in the effective runtime
configuration. The existing terminal tool and native Kanban CLI supply the
completion contract. Inspect the one-key delta against the protected preimage.
Reload via the native gateway control socket while the gateway is idle. The
prompt section is available when a session builds a new prompt snapshot.

For rollback, remove `context-efficiency` from `plugins.enabled`, then
reload the same profile via the control socket. Preserve the plugin's archived
terminal outputs and the Kanban and session records. Existing session
snapshots can retain the prompt section until a new snapshot is built.
The protected configuration preimage is
`/opt/data/backups/context-efficiency/config.yaml.pre-activation` (mode 0600).
Use it for review. Revert only the opt-in when other settings have changed.

## Metered follow-up

Use direct Codex, minimal Hermes, and optimized production Hermes on the
same model, medium reasoning, and read-only fixture. The smallest decision
run is one three-arm block with an inline fact check and a two-turn
source-cited file investigation. Expect 12–15 model calls. Cap at 18 attempts
and 450k estimated aggregate input including cached input. Record calls per
correct completed task, accumulated input, and observable account allowance
in a quiet window. Report allowance as inconclusive if the window rolls or
rounding obscures the result. The larger metered experiment stays gated on
a material unanswered question.

## December 4 metered result

The run used the acceptance procedure at `10c54c6`, Hermes v0.23.6 and
Codex CLI 0.166.0. The three arms used `gpt-6-sol` at medium reasoning on the
same account with a disposable read-only Git fixture. Both Hermes profiles
exposed terminal and file tools. The optimized profile used the production
context and output settings and the installed context-efficiency code,
whose digests matched the pinned source. The fixture excluded unrelated
production integrations, memory and tools. The meter admitted 18 provider
attempts and 273,985 estimated input tokens, including cache reads. Provider
usage totaled 165,300 input tokens, including 104,960 cache reads. All
attempts returned successfully at the provider. No quota reset or exhaustion
occurred. Hermes's native session usage agreed with the request totals.

| Arm and task | Calls | Tool rounds | Input | Cache reads | Uncached input | Output | Reasoning | Elapsed | Result |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Direct Codex, inline | 1 | 0 | 12,753 | 0 | 12,753 | 7 | 0 | 3.3 s | Correct |
| Direct Codex, investigation | 4 | 2 | 64,321 | 55,808 | 8,513 | 225 | 16 | 15.1 s | Correct |
| Minimal Hermes, inline | 1 | 0 | 4,104 | 0 | 4,104 | 72 | 63 | 9.5 s | Correct |
| Minimal Hermes, investigation | 4 | 2 | 28,267 | 15,360 | 12,907 | 162 | 35 | 15.7 s | Terminal check correct, Git follow-up blocked |
| Optimized Hermes, inline | 1 | 0 | 4,320 | 0 | 4,320 | 33 | 24 | 9.0 s | Correct |
| Optimized Hermes, investigation | 4 | 2 | 19,609 | 15,616 | 3,993 | 190 | 70 | 13.5 s | Terminal check correct, Git follow-up blocked |
| Optimized Hermes, isolated milestone | 3 | 2 | 31,926 | 18,176 | 13,750 | 521 | 135 | 23.8 s | Native completion verified, fresh context untriggered |

Reasoning is included in output. Cache writes were zero in Hermes and in the
Codex turn usage events. Codex CLI supplies the first call's usage. The relay
supplies per-call deltas thereafter because the Codex resumed-turn usage
event includes the preceding turn. Elapsed time covers the client turns
and excludes allowance snapshots.

- The no-tool inline check isolates cold harness input. Minimal Hermes
  used 8,649 fewer input tokens than direct Codex (67.8%). Optimized Hermes
  used 216 more input tokens than minimal Hermes (5.3%).
- On identical terminal work, minimal Hermes carried a 19,723-byte tool
  payload into the next request. Optimized Hermes carried a 4,333-byte
  preview (78% smaller) and retained the original in a verified mode-0600
  archive. In call order, investigation input was 12,795 → 16,737 → 17,333
  → 17,456 for Codex, 3,865 → 8,012 → 8,139 → 8,251 for minimal Hermes,
  and 4,081 → 5,054 → 5,181 → 5,293 for optimized Hermes. The optimized
  investigation spent 30.6% less input than minimal Hermes across the
  observed calls. Both Hermes follow-ups hit Git's ownership check on the
  read-only mount. That fixture error prevents an equal-correctness
  comparison of complete investigations. The ownership exception was
  scoped to the disposable milestone profile.
- The last three attempts produced one native completed Kanban run, an
  unassigned linked card and a verified fixture Git revision. The native
  file reader returned 400 lines and 46,098 bytes on the wire, below the
  64 KiB of retained history required before completion. The next
  provider request retained the history and the original cache key. The
  reply used the supplied checkpoint for the last ID and identified that
  it had only seen the first 400 lines. An independent fixture read verified
  both IDs and the pinned setting. Live fresh-context savings remain
  unverified.
- Session allowance displayed 62% → 64% → 65% → 66% → 67%. Weekly
  allowance displayed 64% through the three comparison arms and 65% after
  the milestone. The session counter had already moved from 55% to 62%
  during preflight with zero forwarded benchmark calls. These rounded
  account counters cannot attribute allowance savings to any arm.

Keep the current terminal preview. This sample gives no measured basis for
additional context optimization or a broader metered run. Any future live
handoff measurement needs a read-only Git ownership preflight and enough
retained tool results on the provider wire to cross the threshold before
completing the card. The experiment made no production changes.
