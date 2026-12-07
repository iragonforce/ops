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

## Rollback

Drain any active Tensor work. Stop and disable only the Nexus
`hermes-tensor-handoff.service` and restore the existing worker modules to the
recorded predeployment revision. Use the Git-owned installer with exact
targets and live digests. Remove the matching Tensor broker drop-in and
reload systemd. Restart the restored Nexus broker through its historical
fenced startup procedure. Preserve the outbox, source receipts, Tensor job
database and native outputs. Stabilize or drain unacknowledged Nexus
receipts before reverting the runtime if they need immediate execution.
