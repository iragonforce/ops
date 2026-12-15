# PDF-to-atomic-note pilot

## Shipped and verified

The opt-in `shared/scripts/vault-pdf-pilot.py` is a small, two-step operator pilot, not a scheduled vault service. It verifies existing MinerU artifacts on Tensor and makes a private review bundle over the existing Nexus Qwen broker. It reuses the vault's own note ID function, submits independent atomization/correction/link/card prompts, restricts links to a prefiltered index and validates exactly three literal-grounded answers per note. See `man/tensor/vault-pdf-pilot.1`.

The real Tensor FIFO converted a two-page scanned course worksheet. Both native page records matched the PDF page count and the principal artifact hashes matched the GPU receipt. This input produced no separate image files, so copying valid/missing images was tested with fixtures, not a production slide deck. OCR introduced some math transcription errors; the lecture Markdown is a preserved extraction, not a verified facsimile. The existing local Qwen model generated three atomic review drafts, nine cards and candidate links. A separate opt-in VoxCPM2 run produced a valid 48 kHz WAV with 261,120 frames. The private review bundle was delivered outside the live vault. No ordinary note or drawing was edited and no note or course artifact was published to public Ops.

The focused tests check path traversal and exclusions, missing and valid extraction assets, strict JSON reading and exactly-three literal grounding. Launching the existing GPU controller put Tensor in visual standby. Two desktop services with resident compute contexts were temporarily stopped so the existing admission guard could safely proceed; both were restarted and Tensor returned to USER after the pilot. The GPU scheduler and leases were not modified.

## Limits and next gate

This milestone does not enable automatic intake, long-document chunking and durable Git cursor reconciliation, `#empty` processing, Dataview, or automatic narration/publication. Review drafts still need human accuracy, Obsidian rendering and True Recall import checks before promotion. The course PDF input and local worktree edits were left in place. Do not enable vault automation from an unreconciled working copy.
