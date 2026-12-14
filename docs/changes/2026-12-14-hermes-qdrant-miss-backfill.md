# Nexus Hermes verified project-memory backfill — December 14, 2026

Nexus Hermes now distinguishes a coverage gap from a search outage. A valid
miss followed by verification can result in a current document in the owning
public project. An existing adequate source should be reconciled, not copied.
The existing writer discovers changed Ops current Markdown and selects explicit
verified bullets from published Git without Gemini. Dated atomic records stay
historical. No new timer, service, origin, profile or Qdrant collection was added.

## Verified rollout

Implementation: `08126c4fc7f5479106ebd6aac4b3b3b2e6fc7e03` and retrieval
follow-up `38052efc413498a11babe247d395aab8d44611f7` on public Ops
`consolidate`. The Nexus host and default Hermes checkouts were fast-forwarded
through the follow-up; unrelated host changes were preserved. Only the
default gateway's idle Qdrant MCP subprocess was refreshed to pick up the
new adapter code; the gateway and Qdrant database were not restarted.

- Verified: `shared/tests/test_hermes_atomic_memory.py` passed all 10 tests, including published ancestry, deterministic Ops selection with Gemini deferred, current-document discovery, and filtering Markdown examples.
- Verified: `python3 -B -m unittest discover -s shared/tests -p 'test_qdrant*.py' -q` ran 52 tests with three environment-dependent skips; the seven local-intelligence tests also passed. The new shortlist regression failed before the fix and passed after it.
- Verified: the guarded installer wrote the new Nexus `SOUL.md`; SHA-256 and ownership/mode matched the intended source and the follow-up dry run reported one unchanged target and zero conflicts. A fresh default CLI session used the new coverage/outage dispositions and ran a native lookup.
- Verified: the existing deferred-Gemini `sync-atomic` entry point discovered and selected the published `docs/current/hermes-memory-gap-recovery.md` canary. Once Tensor resumed admission, Qdrant held atomic point `d6be3ace-496e-5bd0-a11b-7aba33d6a67e` with a 4,096-dimensional vector and a digest matching the exact published line 21. The writer recorded that point in its completion receipt. After repeat reconciliation the exact atomic ID count remained one.
- Verified: a fresh, repository-filtered KeyCue control returned a KeyCue passage, not the Ops canary; the corresponding native MCP results were checked rather than inferring isolation from the CLI's answer.
- Verified: separate fresh default Nexus sessions returned the same atomic point first for the original query and its natural paraphrase. Both native MCP results cited `docs/current/hermes-memory-gap-recovery.md:21` at `38052efc413498a11babe247d395aab8d44611f7`.
- Verified: after host `ops-readiness` and a successful `sync-ops` stage, a fresh scoped local-intelligence check cited the Git-backed Ops document at `docs/current/hermes-memory-gap-recovery.md:19–31`, including the verified fact. The citation identified the Ops document origin, not the atomic point.

## Live recovery and ranking

The first production canary lookup returned an embedding error; a later
fresh-session native lookup returned `no_matches` while the canary point was
still pending. Tensor's worker repeatedly reported `An unowned compute workload
is still resident` while visual standby was active. With separate owner
authorization, temporarily stopping the desktop clients holding GPU contexts
allowed the existing worker and host reconciliation to proceed. A notification
service runtime mask was removed and the service verified active after the
checks. Tensor remained in visual standby; Wallpaper Engine declined to start
under its existing standby condition, and SwayOSD remains on its native wake
path. No persistent admission policy, timer, worker or collection was changed.

After indexing, the original keyword query could still miss: a read-only
Qdrant comparison with the same query vector placed the point 54th in the
mixed pool, beyond the adapter's 50-candidate shortlist, but first among
Ops atomic points. `shared/scripts/qdrant-memory-hermes-mcp.py` now reuses
the vector for a bounded supplemental shortlist and can reserve one slot for
the highest-ranked currently verified Ops atomic point on explicit multi-result
Ops searches. It preserves published Git verification, the existing deadline,
scoped document-only results, and other-repository behavior. It neither treats
the score as confidence nor changes the indexed evidence.

The optional closed-chat selector still reported its pre-existing `RuntimeError`
after successful Git-backed stages. Those runs continued to preserve the chat
cursor; this is separate from the verified current-memory backfill.

## All three hosts, including ordinary questions

- Verified: the guarded Nexus deployment of `edd3f79d9279889bbb043d1a00d5529b948c75bc` made the coordinator's host-question scope explicit in `hosts/nexus/files/srv/containers/data/hermes/data/SOUL.md`. Live bytes matched Git, mode remained `0600`, and the follow-up installer dry run showed zero conflicts and no pending writes.
- Verified: two fresh default Hermes CLI sessions asked ordinary questions without naming Ops: one about Tensor's Ctrl+L display wake and one about SSH fallback for Nexus and Qubit. Each native tool trace showed one `current=true`, `limit=3` lookup scoped to `iragonforce/ops` before terminal checks of documentation. Neither question called for new documentation or a host change.

Rollback: revert the scoped implementation and documentation in public Git,
then use the same manifest-guarded installer to restore the previous `SOUL.md`.
Retain all Qdrant points, cursors and pending requests. Refresh only the Qdrant
MCP connection after the source revert. Verify the live file and a fresh session.
No writer configuration needs reverting.
