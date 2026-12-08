# Nexus CPU fallback for interactive Qdrant retrieval

The default Hermes gateway now gives the existing Tensor FIFO eight seconds
for each interactive query and uses a bounded Nexus CPU route when Tensor
declines, is unreachable, or cannot return within that window. The fallback
uses the same 29.5-second MCP deadline, collection, and Git verification.
The Nexus Qdrant Compose project owns the query-only Ollama container. It uses
Ollama 0.40.21, a read-only model store, four vCPUs, 6 GiB of RAM with no
additional swap, a single inference slot, and a 90-second idle unload.

The Ryzen 7 3700X had about 8 GiB of available RAM and under 0.5 GiB of free
swap at the baseline. Ollama projected 16,066 MiB for the exact Tensor FP16
weights and runtime buffers. The isolated 6 GiB trial returned HTTP 500 in
6.04 seconds and recorded one container-local OOM kill. The benchmark FP16
artifact was removed. Qdrant, Hermes, n8n and Checkmk kept their original
container instances during the trial.

The same 8B model at Q4_K_M returned 4,096 dimensions with paired vector
cosines of 0.987186–0.992622 over six infrastructure queries. Exact Qdrant
rankings over the Ops and atomic-memory origins shared 9–10 of the top ten
and 2–3 of the top three. Three of six retained the same rank-one point.
The CPU artifact serves queries only. The durable indexing jobs continue
using FP16 on Tensor.

Tensor embeddings via FIFO took 4.03–5.40 seconds. Nexus CPU took 7.25 seconds
on the cold query and 0.56–0.79 seconds on warm queries, with about 5.7 GiB of
peak anonymous plus mapped memory. Two concurrent warm queries returned in
0.39 and 1.03 seconds. A 2,500-character, 335-token warm query took 12.92
seconds. Across the concurrent workload probe Qdrant readiness p95 was
1.02 ms at baseline and 1.82 ms under load. Hermes health p95 was 1.84 ms at
baseline and 2.86 ms under load. The host retained at least 3.36 GiB of
available RAM in that probe. The separate pre-FP16 Q4-only probe recorded
zero OOM kills. These samples describe short concurrent service checks.

The deployed implementation is `e26f7a2`. Git publication used the existing
guards. Nexus and the default Hermes checkout fast-forwarded independently.
Only the Qdrant MCP connection was refreshed in the running gateway. The
existing Qdrant instance stayed green with its 4,096-dimensional cosine
collection. The timer and path watcher remained active.

Fresh ordinary Hermes sessions retrieved the same current atomic record for
`Persistent=true` on the CraftControl backup timer in each required
condition. Its point ID is `f40a0418-32f7-5127-ba1e-5344b82c787c` and source
is `hosts/nexus/files/etc/systemd/system/craftcontrol-backup.timer`. Direct
MCP measurements include Qdrant retrieval and Git verification. CLI
measurements also include the model and client.

| Tensor condition | Query route | Direct MCP | Ordinary CLI |
| --- | --- | ---: | ---: |
| IDLE | Tensor FIFO | 4.53 s | 23.26 s |
| USER | Nexus CPU | 2.19 s | 24.09 s |
| Unreachable from Hermes | Nexus CPU | 1.09 s | 13.06 s |

The unreachable test used a temporary host route in the Hermes container
network namespace. It was removed after the test. A later ordinary session
also returned the same point while Tensor's SSH route was timing out during
its reboot. That MCP call took 10.93 seconds and the CLI took 25.88 seconds.
The successful ACTIVE probe returned the same timer point in 16.73 seconds.
Tensor reported ACTIVE both before and after this fresh lookup. The Nexus
Ollama log recorded the CPU embedding request at 8.40 seconds after the
eight-second Tensor budget. The cutoff and CPU selection under a persistent
queue timeout also passed regression coverage.
The production CPU cgroup recorded zero OOM events and zero restarts after
the live tests.

For rollback, remove the fallback URL from the existing Qdrant MCP config
and reconcile only that MCP connection. Stop the `qdrant-query-embedding`
Compose service. Restore the prior Compose definition or revert `e26f7a2`
if source rollback is needed. Preserve the Qdrant storage, writer state and
Tensor queue. The verified Ollama model artifact can remain staged.
