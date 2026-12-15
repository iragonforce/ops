# 2026-12-15: Ground PDF pilot concepts in numbered source lines

The PDF pilot now asks Qwen for a concept title and a numbered source line rather than asking the model to transcribe an exact quote. It resolves the line number back to text from the reviewed Markdown and rejects out-of-range or non-integer references. This removes a spurious failure when the model slightly changes a TeX quote; a valid reference alone does not prove that the concept or draft is mathematically correct.

## Verification

- Ten focused tests passed, including exact source lookup and refusal of invalid line references.
- Re-ran the existing Nexus Qwen handoff against user-reviewed output of the two-page scanned PDF. The saved first-stage receipt completed and the remaining jobs ran via Tensor's managed FIFO. The run produced three review-only drafts with nine literal-grounded flashcard lines and three link references. The scheduler returned to IDLE with no unfinished jobs. Neither host's GPU configuration nor the live vault was modified by the rerun.
- Manual review found imprecise math wording in the drafts, notably a sufficient condition phrased as necessary. Drafts were therefore kept private and not promoted. This check confirms processing and grounding mechanics, not correctness of the model's explanations.

Rollback: revert the numbered-source selection change on the pilot branch if required. Do not overwrite the reviewed PDF extraction or import unapproved notes. See `man/tensor/vault-pdf-pilot.1`.
