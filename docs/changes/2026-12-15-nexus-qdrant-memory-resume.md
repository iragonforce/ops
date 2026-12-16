# Nexus Qdrant automation resumed after Tensor admission recovery

With owner approval, resumed the existing Tensor FIFO and re-enabled the
existing Nexus `qdrant-memory.timer` and `qdrant-memory.path`. This restored
automatic ingestion without changing the scheduler, writer, or collection.
The checked implementation was the published Ops revision
`46b23b550db197a9ca5ba8e62be7c68220a1c512`.

## Checks

- Verified: Tensor queue readback showed `paused=0`. All three previously held chat jobs completed on their first attempts, followed by completed embedding jobs. No replacement chat receipts were submitted.
- Verified: both Nexus triggers read back as enabled and active. The first reconciliation after reactivation finished successfully, including the Ops document index stage, and the timer reported a next run.
- Verified: a fresh question about Tensor's wallpaper stop order previously retrieved only part of a multiline Markdown bullet. The current Ops document now gives each checked fact its own single-line bullet. The deferred-Gemini writer selected both from the published source, completed the request, and Qdrant exact-point readback matched the published lines and their digests.
- Verified: a new default Nexus Hermes session answered that Tensor stops verified wallpaper renderers before GPU reclaim. Its native Qdrant result included point `4656b62d-388d-553f-a958-d7b3609e6f99` and published source `docs/current/README.md:143`. No Git or host fallback was needed for that answer.

Inspect service history with `journalctl -u qdrant-memory.service` and the
schedule with `systemctl list-timers qdrant-memory.timer`. The paused state
can be restored through the existing queue's `pause` command and the Nexus
triggers can be stopped and disabled if requested. These actions do not undo
completed jobs or alter Qdrant data. Unrelated model-only pending requests
were not forced through the deferred selector.
