# Nexus Qdrant pipeline audit — December 19, 2026

Nexus now records lookup attempts and distinguishable outcomes, discovery after
lookup, eligible published source requests, durable embedding receipts and
verified point readbacks in the existing private Hermes memory state. The
reader can correlate later citations of an indexed point. No transcript, query
text, embedding payload, or exception message is copied into this audit. Tensor
continues to own its GPU journal; the Nexus reader resolves a broker ID to the
Tensor receipt without reading the input or result.

## Verification

- Verified: the guarded install applied the default-profile `qdrant-session-close` hook from `d19dadc5f6580edbd240bd731000a04e5457261f`; live bytes matched the repository, the directory is mode `0700`, and the audit log is mode `0600`. The gateway acknowledged its plugin reload and reconnected only the idle Qdrant subprocess. No gateway, Qdrant database, Tensor worker, path or timer service was restarted for this change.
- Verified: a live scoped read with an intentionally unmatched facet logged `NO_MATCHES` at WARNING; a fresh ordinary CLI session that inspected Git after its native lookup logged `DISCOVERY_TOOL_OBSERVED`, `ANSWER_AFTER_DISCOVERY`, and `LOOKUP_SOURCE_LINKED`. A separate fresh session logged `STARTED`, `CANDIDATES`, and `CITED_WITHOUT_FALLBACK` under one lookup ID.
- Verified: the published audit runbook request `8c446ed63b2f52649b007fbfc5437ef2` logged a durable verification embedding `WAITING`, then `EMBEDDING_READY` and `POINT_VERIFIED`. Exact Qdrant readback of new point `75cf6b0c-9fdf-5dec-98f9-e5cdcb85363f` matched its published source line and completion receipt. Broker job `7f86ba9e-837b-5263-9f7b-be0d8aa21cfa` mapped to Tensor job `001d63dc-8627-4455-bec6-c2ca5774e25c`, whose native journal recorded one successful attempt.
- Verified: `pipeline-log --trace b22d47982a624259bbfc9d98aad063d4` joined the fresh answer's citation to the exact new point, the writer request, and embedding events. The separate summary counts reused points and does not equate candidate returns with an answered question or estimate token savings.
- Verified: 61 Qdrant tests ran with three environment-dependent skips, all 11 atomic tests passed, and all seven local-intelligence tests passed. The writer integration test caught an audit keyword collision and verified that a durable wait can lead to a verified point after the fix, using an isolated state directory. Live checks did not intentionally disable Tensor or Qdrant.

The audit includes early rollout probes, including a small set of test events
before the test sink was isolated; those are not ordinary usage statistics.
For a clean comparison window, use `pipeline-log --summary --since
2026-12-19T15:36:00Z` after several ordinary chats. Historical records were not
deleted or reconstructed. The operator commands and interpretation are in
`docs/current/hermes-memory-gap-recovery.md` under **Audit the pipeline**.

Rollback: revert the scoped code changes, use the manifest-guarded installer
on the one lifecycle hook, reload that profile's plugins and refresh only its
Qdrant adapter. Retain existing receipts and audit files. The writer, Qdrant
collection, Tensor queue and Nexus triggers otherwise keep their existing
configuration.
