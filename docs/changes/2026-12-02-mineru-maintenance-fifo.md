# Native MinerU PDF conversion on the Tensor FIFO

The existing production-readiness card is `t_e9b50fba`. Tensor runs
`c8d16c4` for the shared worker and the deployed MinerU 4.2.3 adapter.
The staged PDF adapter from `d5ba5e5` supplies protected input staging, the
dispatch checkpoint, and result reconciliation. The common worker holds the
existing queue lock and lease and claims the oldest typed job. No extra
router, service or installation is required.

The installed local parser and the native WebUI artifact writer run together
in a one-shot process. The parser uses the standard tier with automatic
OCR and image analysis. The queue UUID is the local execution identity.
The worker verifies all three artifact digests, keeps the existing native
output root, and records completion only after process exit and lease
release. Ambiguous or expired conversion attempts stay failed and require
native result reconciliation.

The WebUI's router retains GPU models for its application lifetime, so
queued PDF work requires an operator-controlled maintenance window. The
worker admits PDFs only with the existing WebUI inactive and its native
start guard in place. Follow `tensor-mineru-adapter(1)` for the temporary
systemd drop-in and marker. The queue does not stop or restart the WebUI.
The operator restores prior service state after pending PDF work is terminal
and GPU cleanup is verified.

## Acceptance

- During the authorized maintenance window, the active WebUI was stopped
  normally. An attempted start was rejected by the temporary systemd guard
  before any submission.
- A synthetic one-page PDF at sequence 96 used CUDA under one
  `mineru-standard` lease while the embedding at sequence 97 stayed pending.
  The PDF completed first and yielded the exact fixture text, native middle
  JSON, Markdown and structured JSON with verified hashes. The embedding
  then produced one 4,096-dimensional vector. Both completed once.
- A focused isolated interruption check advanced past an expired fenced
  PDF claim. It became failed and could not be replayed, and the next FIFO
  job remained the head. No live conversion was interrupted for this check.
- The temporary start guard was removed after the lease returned to normal
  with zero owners. The WebUI was restored to active and returned local
  HTTP 2xx. The transient FIFO worker was inactive and no CUDA context
  remained. Existing files and all queue records were retained.

## Rollback

Wait for accepted PDF work to reach terminal state and verify zero leases.
With the transient worker idle and its lock held, restore the worker from
`90104ea`. That worker still serves the accepted embedding, Qwen and
VoxCPM2 paths. Preserve the schema-4 queue, staged PDFs, manifests and native
artifacts. Remove only the maintenance guard created for the active window
and restore the WebUI to its recorded prior state. Keep the adapter available
for reading already recorded PDF results until archival is authorized.
