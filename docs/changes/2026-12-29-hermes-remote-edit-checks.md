# Nexus Hermes remote edit checks — 2026-12-29

The coordinator now checks every file header before submitting a patch. Tensor and Qubit paths belong to other filesystems, not to the container's write root. For authorized non-sensitive edits, patch local scratch copies, check for drift at the destination, transfer through the approved SSH route and compare each result. See [the verifier behavior](../current/host-operations.md#remote-edit-warnings-in-nexus-hermes).

- Verified: The installed Hermes target extractor identified both targets in a two-file patch. A read-only `get_write_denied_error` check classified Tensor runtime paths as outside the write root and local scratch copies as allowed.
- Verified: A shell and a Python fixture were patched together locally. On Tensor both SHA-256 comparisons passed and both fixtures ran successfully in a private runtime directory.
- Verified: `agent.prompt_builder.build_context_files_prompt` for the Nexus coordinator's working directory included the new `AGENTS.md` rule. Comparing the live file with its baseline showed only the one additional rule.

This is a coordinator workflow change, not a Hermes binary change. The verifier, existing chat history and write boundary are unchanged. To roll back, remove only the added rule in the managed and live copies, retaining their other differences, and check the rendered project context again.
