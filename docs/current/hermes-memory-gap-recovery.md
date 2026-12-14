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

## Current Ops evidence while Gemini selection is deferred

- Verified: Nexus Hermes discovers explicit verified bullets in changed public Ops current documents and selects them without Gemini; the deferred-provider and discovery regressions in `shared/tests/test_hermes_atomic_memory.py` verify this path.

Write visible top-level `- Verified: ...` bullets under descriptive headings,
one standalone fact per bullet, naming the source or check and its result.
For a settled decision, state what was decided, why, and the authoritative
source; don't imply implementation without evidence. Replace an obsolete
current fact rather than adding a contradictory one. Keep historical reports
in `docs/changes/` and pending work distinct from verified results. For atomic
extraction use a focused document of at most 24,000 bytes and up to six
accepted bullets per source. Examples and comments do not count as evidence.

## Confirm the backfill

1. Publish through the owning repository's authorized Git path. On Nexus the
   existing writer discovers eligible published revisions; on Ops, verify
   the host checkout and `sync-ops` too if scoped search matters. For the host
   preflight run `python3 -B ~/ops/shared/scripts/qdrant-memory.py ops-readiness`.
2. Inspect Qdrant writer counters and the exact point ID. If an adequate Ops
   source predates the cursor, run `python3 -B /opt/data/workspace/ops/shared/scripts/qdrant-memory.py queue-report PATH`
   in the default Nexus Hermes environment and wait for the existing writer.
   A request ID is not proof of indexing, and an indexed point is not proof
   of ranking. Check the existing `qdrant-memory.service` journal for the
   atomic outcome; if Tensor is unavailable the request remains pending.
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
