# Hermes milestone continuation and CraftControl validation

The December 4 Minecraft run reached 220,917 prompt tokens without a
fresh context because its verified milestones were recorded in Git.
The prior selector required a completed Kanban run. During CraftControl
validation, repeated dependency installs and a parallel coverage run
accounted for five timeout events and 19m 37s in the tool logs.

## Hermes

Ops `015eb4659c3468e6abbbdceac407ad1fac519f73` adds a Git milestone
receipt to the existing context-efficiency plugin. It independently
reads back a structured checkpoint and exact source lines from the
authoritative Ops remote-tracking tip. A plain Git commit or push cannot
trigger selection. The original user instructions and subsequent messages
survive the rewrite, and the full transcript remains in the same session.
The selector requires 64 KiB of preceding tool outputs, checks tool pairs
and known uncertain outcomes, and falls back to full context when evidence
cannot be verified. Use the
[ordinary milestone workflow](../current/hermes-git-context-handoff.md).
The existing Kanban receipt and lifecycle remain available.

The pinned Hermes image passed six network-isolated tests. The scripted
TUI run read back a published Git fixture through the native terminal,
resolved the original Git evidence despite a dirty decoy, and executed its
synthetic effect once. The new provider cache key and pinned checkpoint
appeared in the same session, with the full older evidence still in
SQLite. Malformed, stale, wrong-origin, uncommitted, ambiguous and
unsettled cases fell back to full context. The preserved Kanban CLI and
TUI fixtures also passed. The first post-milestone request went from
135,082 to 18,941 serialized bytes, and the nine-request fixture went from
750,728 to 410,439 bytes. The comparison is against the fixture without
context-efficiency. These are payload sizes and do not measure allowances.

The Nexus guarded installer changed only the owned context-efficiency
Python target. The native hot reload succeeded at gateway PID 380 with
five adapters rewired and no container restart. Docker health remained
healthy. No live provider inference was used. Prompt guidance loads when
Hermes builds a new prompt snapshot.

For rollback, use the plugin source at `0b3af89` and the current deployed
digest as the guard in a rollback checkout. Preview and apply only the
plugin target, restore the manifest digest to match, and reload through
the same idle gateway control path. Preserve the Git records, sessions and
protected evidence.

## CraftControl

The wrapper is owned by the CraftControl fork. The independent
`fix/frontend-validation` branch publishes
`ffbce19794d663ccab5e48a6310dc7aae5b163d9` directly on `8624272`, so it
carries no staged panel changes. The default gate installs once from the
lockfile, prefers the available cache, and uses one bounded network
attempt only on a cache miss. Static checks, targeted tests, full tests
and coverage have separate diagnostics and deadlines. The default serial
Jest run collects coverage and validates fresh LCOV separately. Selected
phases can reuse the verified dependency tree.

On Nexus with Node 26.12.1 and npm 12.2.2, the fork-main validation
passed 47 suites and 692 tests in 8.762s end to end, with 97.59% line
coverage. Applying the wrapper in a disposable checkout of the staged
panel passed 48 suites and 696 tests in 8.581s, with 94.72% statement,
88.43% branch, 90.05% function and 97.54% line coverage. The install took
2.04s and instrumented serial Jest took 4.855s. The uninstrumented and
targeted commands reused that install. Six fixtures exercised invocation,
cache misses, retry bounds, timeout and resume behavior. Native validation
used the existing offline cache. The network fallback and Docker
argument forwarding were verified in fixtures. A real Docker fallback run
was unavailable because the local `node:22-alpine` image was absent.

The fork's main branch, staged panel branch and production checkout were
left in place. To roll back the validation change, revert `ffbce19` in
the consuming CraftControl branch. No Minecraft or panel service rollback
is required.
