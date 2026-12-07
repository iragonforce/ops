# Tensor durable GPU handoff while unavailable

The previous Nexus Qwen broker committed source metadata only after Tensor
acknowledged submission. Its callers lost the operation if Tensor was
unreachable before acknowledgment. Scheduled Qdrant writers already stored
private recovery intents on Nexus. Native TTS and MinerU previously needed a
live Tensor for their initial submission.

The existing isolated Nexus broker now commits an outbox receipt before
responding. It retries the original submission and reconciles the existing
Tensor job ID and result. Qwen preserves the exact Tensor request identity.
Embeddings, VoxCPM2 and MinerU use the existing Tensor input digests. The
authenticated broker transports typed requests only. PDF submission permits
a bounded PDF attachment. TTS and PDF artifacts remain in their protected
native Tensor locations. Nexus caches their validated result metadata and
caches the actual Qwen text and embedding vectors.

The existing Nexus worker process is now supervised by systemd. Its startup
reapplies the established SSH-only rules to the existing container namespace.
Tensor keeps the same USER, IDLE and ACTIVE controller and FIFO. Requests
stay pending on Nexus during a connection failure or USER. Scheduled Qdrant
writers retain their existing cursor and recovery-intent contract.

## Production acceptance

- The controlled outage rejected Tensor SSH only inside the existing Nexus
  worker network namespace. The Nexus broker committed four pending
  receipts, with zero Tensor acknowledgments. A service restart preserved
  all four original receipts. Restoring the connection while Tensor was in
  USER left them pending and gave the GPU no lease.
- The real standby transition let the Nexus broker dispatch without caller
  replay. Tensor ran Qwen 232, embedding 233, VoxCPM2 234 and MinerU 235 in
  FIFO order with one attempt apiece. Later jobs stayed pending while one
  ran. Qwen returned the expected answer, the vector contained 4,096
  dimensions, the narration had verified WAV metadata, and the PDF had
  three verified artifact hashes. The PDF attachment exceeded the legacy
  JSON framing limit and reached the native parser intact.
- A separate live fault injection discarded a Qwen acknowledgment after
  Tensor committed it. Reopening the Nexus outbox and replaying recovered
  FIFO 236 with one row and one inference attempt.
- The existing interactive SSH provider refused USER in 0.24 seconds. All
  four cached results were available over the Nexus socket during another
  controlled route outage. After a separate broker SIGKILL, systemd
  restarted the broker and it returned a completed receipt from SQLite.
  The original namespace rules were the sole remaining nftables table.
- The focused Tensor suite passed 207 tests. The existing interactive
  Qdrant suite passed all 10 tests. SQLite quick checks succeeded. Final
  Tensor state was IDLE with 200 durable job records, zero unfinished jobs,
  zero holders and no CUDA compute context.

Full physical power-off or reboot was outside the live acceptance. Nexus
caches validated narration and PDF result metadata. Reading the native
audio and PDF artifacts requires Tensor's storage to be available.

## Deployed source

Runtime changes are `56780f4`, `08e472d` and `286380a`. The guarded
installer updated the existing Nexus worker provider, its outbox module,
the host supervision unit and its namespace-rule source. On Tensor, it
updated the restricted broker and shared FIFO worker and installed a
read-only PDF result bind for the socket service. The Nexus handoff manual
was updated. The manifest records nine deployed hashes and modes. The
systemd unit is enabled on Nexus, and Tensor's existing socket stays active.

## Rollback

Drain any active Tensor work. Stop and disable only the Nexus
`hermes-tensor-handoff.service` and restore the existing worker modules to the
predeployment runtime at `da49a43`. The new outbox module and namespace
rule file can stay inert. Use the Git-owned installer with exact targets
and live digests. Remove the matching Tensor broker drop-in and
reload systemd. Restart the restored Nexus broker through its historical
fenced startup procedure. Preserve the outbox, source receipts, Tensor job
database and native outputs. Stabilize or drain unacknowledged Nexus
receipts before reverting the runtime if they need immediate execution.
