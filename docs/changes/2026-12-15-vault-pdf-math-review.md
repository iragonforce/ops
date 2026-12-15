# 2026-12-15: Separate PDF math rendering from OCR approval

The review-only PDF pilot now preserves the input PDF and unchecked MinerU Markdown, generates a separate Markdown preview with conservative Obsidian math wrapper normalization, and reports structural issues against the raw extraction. It detects common delimiter, brace, and environment errors outside code; it does not repair inferred formulas. A new export is required for older bundles. The generator stops before model submission for math-bearing input until a reviewer supplies the SHA-256 of the exact reviewed Markdown. A separate corrected Markdown input is supported. Neither the live vault nor the GPU scheduler is changed.

## Verification

- Nine focused unit tests passed, including unchanged code and currency, malformed LaTeX, and review acknowledgement bound to the exact version of the original or corrected Markdown.
- Re-exported a two-page scanned worksheet from retained Tensor MinerU output. Both original Markdown and PDF copies matched their hashes. The audit found 20 math expressions with zero structural findings, and all 20 rendered in Qubit's installed Obsidian MathJax. This does not certify their mathematical content.
- Tensor's local forced-OCR `pdf2md parse` and independent Tesseract pass produced separate comparison outputs. Native and forced MinerU runs disagreed on some math spans; no pass was selected automatically as ground truth. The real review bundle was refused before a model receipt or draft was written when no acknowledgement was supplied, and it was delivered privately outside the vault.

## Rollback and limits

Revert this change on the pilot branch if needed; preserve existing review artifacts and never promote an unreviewed extraction from an older version. The unit tests do not implement a complete Markdown/TeX grammar. This change does not enable automatic intake, correct pre-existing vault notes, or certify OCR accuracy. See `man/tensor/vault-pdf-pilot.1`.
