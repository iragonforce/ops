# 2026-12-27 — Project memory coverage and local embedding admission

**Production status:** Tensor writes FP16 documents. Nexus can serve Q4 queries. Neither Qubit nor Nexus is an enabled FP16 fallback. A pending request is not a successful embedding.

## Coverage and automatic updates

- Verified: The Nexus writer processed two published Ops documents at `f3a8d37102d6a7c19274801d5d38ee7bfc099876` without a manual start. The service journal reported nine verified facts and two upserts; direct Qdrant reads checked all nine vectors, content hashes and published excerpts.

The old selector saved only six records per source and skipped completed selections. `3b7b464`, `ce60fd2` and `5e567ab` retain point identity while paging verification and admitting explicit repairs. Tensor at `bd03d66f554d180a794c589bd1418881957905f0` went from 36/64 eligible facts to 64/64, no conflicts. The four repaired sources contained 53 checked vectors, including the 28 missing IDs. This counts eligible facts, not every line of every project.

`822ee2a` separated published Markdown from the operator checkout. `a02957a` added deterministic capture and reversible retirement. The reviewed 59 legacy deferrals were archived without deleting points or selected work. Use `project-coverage` at the registered tip, `pipeline-log --trace ID`, and the `ATOMIC` journal summary; unit exit alone cannot prove a write.

## Retrieval and recovery

A ten-chat controlled benchmark produced seven correct cited shortcuts on eight positive prompts. Both controls behaved as expected. One paraphrase returned three other candidates, not the expected point. Five lookups used each query route. This does not establish a general hit rate or stale-candidate starvation. The coordinator has a lookup-first rule; the installed pre-tool IDs do not establish a trusted project, so no universal lock was added.

A fresh Ops chat recovered the coverage answer from the new point, but also queued a redundant investigation. `08c4ad326b548701508086f5ed9082cedf83f533` suppresses capture on cited shortcuts. A second independent CLI lookup cited the same point without a new request. Source-only recovery rechecked seven existing IDs, with no new upserts or Gemini selection. This did not require a restart of active chats. Already loaded clients were not certified as reloaded.

## Deployment and checks

`5344862`, `c94d3ed` and `e148b24` added profile-local activity and recovery. A completed broker receipt matched a Tensor job and a single completion in Cortex. The five successful Nexus CPU queries in the activation window matched five distinct default-profile chat events. Neuron settings and local probe were verified; refusal is not inference. No alternate host had qualifying capacity. Do not lower the reserve or start a second provider to bypass refusal.

`f2cdafb`, `8388672` and `b05c52f` added ownership checks, receipt persistence and admission. At `7c2aa6b121c00d988e7e06a3cb63db25b49767eb`, 146 tests passed across 14 memory, lifecycle and worker modules with lifecycle integration enabled. Fixtures covered lost replies, re-entry, unqualified hosts and bounded batches. These tests do not establish live failover. The published indexers share a bounded wrapper; separate queue-aware Stage 3 consumers retain their local modifications. The host Markdown launcher stays pinned at `a02957a`. `inventory/deployments.json` at `6377e61` records the checked bindings, not permission to replace the manual admission variant.

## Recovery

Preserve Qdrant storage, checkpoints, private job receipts and activity spools. Stop new repair submissions before reverting a writer. Use a compatible reader for paged selections. Revert the lifecycle hook to `822ee2a` through the guarded installer only after digest review. Restore prior host bindings only when idle, retaining manual admission. Restore a retired request only through the reviewed manifest workflow. Never reroute an uncertain submission.

## Continuation

```json context-handoff
{
  "milestone": "Verified automatic Git-to-Qdrant updates, deterministic repair and fresh-chat shortcuts",
  "objective": "Make project memory persistent and observable, with safe Tensor-first local embedding and qualified fallbacks.",
  "requirements": [
    "Prefer current published evidence; investigate real gaps and publish only verified public findings.",
    "Use local Qwen FP16 for durable embeddings and show metadata in the executing profile."
  ],
  "constraints": [
    "Keep manual admission and existing workers intact. Never substitute Q4 for durable FP16. Never replay ambiguous jobs on another host."
  ],
  "approvals": [
    "Scoped implementation and documentation approved; obsolete selection retirement limited to the reviewed cohort. No approval pending for verified changes."
  ],
  "verified": [
    "146 tests passed at 7c2aa6b121c00d988e7e06a3cb63db25b49767eb; 64 of 64 eligible Tensor facts present.",
    "Automatic reconciliation of f3a8d37 and a fresh cited shortcut verified. Legacy request recovered at 08c4ad3 with seven unchanged IDs."
  ],
  "evidence": [
    {
      "path": "shared/tests/test_hermes_atomic_memory.py",
      "line": 205,
      "text": "    def test_legacy_capture_uses_only_verified_evidence_in_deterministic_mode(self):"
    },
    {
      "path": "shared/tests/test_qdrant_memory_lifecycle.py",
      "line": 208,
      "text": "    def test_shortcut_does_not_stage_another_investigation(self):"
    },
    {
      "path": "shared/tests/test_memory_routes.py",
      "line": 130,
      "text": "    def test_restart_and_late_reply(self):"
    },
    {
      "path": "shared/scripts/memory_routes.py",
      "line": 171,
      "text": "    # No qualified Mac identity or separate FP16 CPU provider yet. Do not reuse the Q4 query path."
    }
  ],
  "outstanding": [
    "Verify writer receipts for the closing publications separately.",
    "Qubit and Nexus FP16 execution remain disabled. Qualify capacity, artifact, restricted transport and actual local chat delivery before enabling either.",
    "Reconcile independent Stage 3 runtime modifications before replacing those consumers."
  ],
  "next_action": "Check the closing publications in the writer audit. Keep alternate writers disabled unless measured headroom and the exact artifact qualify.",
  "operation_state": "settled"
}
```
