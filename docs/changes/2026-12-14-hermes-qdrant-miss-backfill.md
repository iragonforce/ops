# Nexus Hermes verified project-memory backfill — December 14, 2026

Nexus Hermes now distinguishes a coverage gap from a search outage. A valid
miss followed by verification can result in a current document in the owning
public project. An existing adequate source should be reconciled, not copied.
The existing writer discovers changed Ops current Markdown and selects explicit
verified bullets from published Git without Gemini. Dated atomic records stay
historical. No new timer, service, origin, profile or Qdrant collection was added.

## Verified rollout

Implementation: `08126c4fc7f5479106ebd6aac4b3b3b2e6fc7e03` on the public Ops
`consolidate` branch. Nexus Hermes uses that code from its managed checkout.

- Verified: `shared/tests/test_hermes_atomic_memory.py` passed all 10 tests, including published ancestry, deterministic Ops selection with Gemini deferred, current-document discovery, and filtering Markdown examples.
- Verified: `python3 -B -m unittest discover -s shared/tests -p 'test_qdrant*.py' -q` ran 51 tests with three environment-dependent skips; the seven local-intelligence tests also passed.
- Verified: the guarded installer wrote the new Nexus `SOUL.md`; SHA-256 and ownership/mode matched the intended source and the follow-up dry run reported one unchanged target and zero conflicts. A fresh default CLI session used the new coverage/outage dispositions and ran a native lookup.
- Verified: the existing deferred-Gemini `sync-atomic` entry point discovered the published `docs/current/hermes-memory-gap-recovery.md` canary, selected its verified bullet, and recorded pending embedding receipts. Exact point readback found that the canary was not yet in Qdrant; no completion was claimed.
- Verified: a fresh, repository-filtered KeyCue control returned a KeyCue passage, not the Ops canary; the corresponding native MCP results were checked rather than inferring isolation from the CLI's answer.

## Pending live acceptance

The first production canary lookup returned an embedding error; a later
fresh-session native lookup returned `no_matches` while the canary point was
still pending. Tensor's worker repeatedly reported `An unowned compute workload
is still resident` while visual standby was active. The host `sync-ops` step was
already waiting on Tensor when this rollout began. Its checkout was left in
place during the in-flight reconciliation. No Tensor desktop process, worker,
admission policy or writer was interrupted.

After normal Tensor admission resumes, inspect the existing
`qdrant-memory.service` and confirm the exact canary point and writer receipt.
Fast-forward the host Ops checkout safely after the existing host reconciliation
settles; preserve unrelated local changes. Run both fresh Nexus direct queries
and the scoped Ops check from `docs/current/hermes-memory-gap-recovery.md`, and
read back the exact point on a repeat reconciliation. Passing requires Git-backed
coverage in the first three results; a queue receipt is not acceptance.

Rollback: revert the scoped implementation and documentation in public Git,
then use the same manifest-guarded installer to restore the previous `SOUL.md`.
Retain all Qdrant points, cursors and pending requests. Verify the live file
and a fresh session after rollback. No writer configuration needs reverting.

```json context-handoff
{
  "milestone": "Ops backfill code published and Nexus coordinator deployment verified; retrieval pending",
  "objective": "Make verified answers to Nexus Hermes Qdrant coverage misses recoverable in a later project session",
  "requirements": ["Preserve Git as the authority; check coverage in the top three for the original question and a paraphrase", "Verify direct and scoped retrieval, no duplicate point, and cross-project isolation"],
  "constraints": ["No private/session evidence in public Git and no new services or Qdrant collection", "Preserve desktop clients, existing GPU admission rules, host checkout changes and pending writer state"],
  "approvals": ["Owner approved scoped implementation and deployment; interruption of GPU-resident desktop clients was not authorized"],
  "verified": ["Implementation revision 08126c4fc7f5479106ebd6aac4b3b3b2e6fc7e03 was published and deployed", "A fresh default CLI made the native lookup and reported no matches while exact Qdrant readback found no canary", "The current Git canary was selected without the model; the KeyCue control did not return it"],
  "evidence": [{"path":"docs/current/hermes-memory-gap-recovery.md","line":21,"text":"- Verified: Nexus Hermes discovers explicit verified bullets in changed public Ops current documents and selects them without Gemini; the deferred-provider and discovery regressions in `shared/tests/test_hermes_atomic_memory.py` verify this path."}],
  "outstanding": ["Resolve or wait for the Tensor GPU admission blocker without disrupting unapproved desktop work", "Verify both direct paraphrases, the scoped Ops origin and repeat point identity; safely advance the host checkout after the current reconciliation"],
  "next_action": "Once GPU admission resumes, read the exact existing canary point and check the running host reconciliation before retrying anything",
  "operation_state": "pending"
}
```
