# Publish Tensor incident enrichment in n8n

Production-readiness card `t_855f7c62` covers publication of the reviewed
`bc24d9f` and `8e04b09` enhancement to existing workflow `Q6fOllamaEnrich01`.
On December 2 the signed-in editor on Qubit applied the four intended fields
and published **Tensor startup and Ollama enrichment (8e04b09)**.

A read-only Nexus check matched the active workflow and its publication record
to version `fc0a4eaf-75fc-4814-ad61-450cee834e01`, published at 18:58:34
Toronto time. All four published field values matched Git byte for byte.
Compared with the last published version, the node count, connection graph,
credential bindings and webhook identity were preserved. The stored editor
snapshot also contains canvas-position changes and omits three explicit
parameters whose installed node defaults equal their previous values.

The authenticated editor ran Manual Replay on the fixture, enrichment and
deduplication nodes. Six synthetic cases generated five distinct reports.
The results distinguished shared path failure, recent Tensor startup,
persistent Ollama failure and recovery. The editor reported 285 ms. The
server recorded manual execution `1122` as successful, with 109 ms between
server start and stop. The replay did not invoke the live webhook, alerts or
downstream actions. A new production outage was outside this check.

For rollback, use the authenticated editor to restore and publish prior
version `18d3b7f7-608c-44b5-a999-0395697cebcd`. Preserve the workflow ID,
credential and webhook registration. Recheck the active publication record.
