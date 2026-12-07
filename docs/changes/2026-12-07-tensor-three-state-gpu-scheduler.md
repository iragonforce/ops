# Tensor's USER, IDLE and ACTIVE GPU scheduler

## Incident

The December 7 worker started embedding FIFO 224 at 10:49:18 EST. At
10:49:19 the lease journal entered `preparing` for the embedding model, with
the wallpaper restore bit set. The worker exited at 10:49:24 and left zero
holders. The embedding expired unclaimed at 10:49:49. Qwen 225 also remained
unclaimed. The deployed lease could automatically recover only a holderless
`preparing` row with the restore bit clear and its old GPU-readiness checks
satisfied. The FIFO skipped reclamation for an abnormal lease and the Qwen
broker required `normal` before acquiring. Those paths kept the stale row in
place. At preflight the RTX 5070 had 10,191 MiB free, below the old 10,200 MiB
threshold. The NVIDIA snapshot attributed 1,493 MiB to Hyprland, which the
old purge excluded. The old journal omitted the original post-stop
readiness failure detail.

## State and ownership

| State | Meaning and effect |
| --- | --- |
| USER | The native controller has withdrawn confirmed visual standby. Interactive embedding and Qwen requests return immediately, while durable work can remain pending. Desktop reclamation and new managed inference are denied. |
| IDLE | Visual standby is confirmed and there is no managed GPU owner. The next FIFO job can reclaim desktop VRAM and commit its lease under the same standby epoch. |
| ACTIVE | A single lease identifies the workload owner by boot ID, PID and process start time. The lease exists before model startup and covers inference and cleanup. New durable requests wait in order. Desktop resume withdraws further admissions while the current job finishes. |

The FIFO uses the existing database, worker lock and transient user service.
The legacy database values remain readable for rollback. A new preparation
uses an in-process lock and does not persist holderless intent. The worker
reconciles legacy intent and verified dead owners automatically. A failed
model drain leaves a recoverable cleanup record which the worker checks
again before admission. A process exit releases the locks, and the existing
transient unit restarts on failure. The native visual standby entry wakes
pending work after a reboot or service stop. Restart recovery checks stable
private results before deciding whether a claim may retry. Ambiguous PDF
conversion remains fenced against replay.

On every admission, the existing PID-safe reclaimer checks the controller's
epoch before each TERM or KILL. It can terminate desktop graphics clients
including browsers, helpers and wallpaper renderers. The Qwen GGUF's size
is a hint that a display-process restart may help. Model startup owns the
actual fit and allocation decision. Tensor's existing seat supervisor
restarts Hyprland and the scheduler reapplies standby DPMS. There is no
per-head reclaim ticket, wallpaper restoration dependency, same-resource
lease sharing or common minimum-free-VRAM admission gate. The active
workload and the control plane are protected.

## Production acceptance

- The new worker cleared the original holderless lease. The Qwen 225
  attempt reached inference and verified reclamation, but the request hit
  its 150-second response deadline. Its queued retry was cancelled because
  the original investigation was already complete. Its receipt remains.
- Reclamation replaced the old Hyprland process through the existing native
  seat supervisor, with SSH continuously available. Free VRAM was observed
  rising from about 10,193 MiB to 11,458 MiB before Qwen loaded. Both display
  outputs were subsequently confirmed in DPMS standby using the deployed
  controller integration.
- The configured Hermes Qdrant MCP returned `ok` in 7.89 seconds through
  embedding 226, using the existing Qwen embedding model. Another current
  search used completed embedding 230 and returned `no_matches`.
- Qwen 227 entered ACTIVE through the restricted broker, returned the
  expected fixture response in 6.9 seconds and released to IDLE after one
  attempt using the existing Qwen GGUF.
- VoxCPM2 228 and MinerU 229 ran one at a time, each on the first attempt.
  Both showed CUDA contexts under their own exclusive leases. The WAV
  passed result validation. The PDF returned the expected fixture text
  and three verified artifact hashes. The MinerU WebUI returned HTTP 200
  in CPU mode alongside the FIFO. Unleased invocation of the managed GPU
  parser was refused. With the live parent-owner guard deployed, PDF 231
  again used CUDA and returned three verified artifacts after 26.3 seconds.
- On Tensor, an isolated worker was sent SIGKILL during preparation. The
  next process took the existing locks, found the original pending receipt
  with zero attempts and completed it through IDLE, ACTIVE and IDLE.
  Production jobs and databases were outside this fault injection.
- The focused Tensor suite passed 201 tests. All 10 interactive Qdrant
  regressions passed. Python compile, user unit verification, guarded
  install, and SHA-256 and mode readback passed for all 20 targets.
- Final state was IDLE, with 195 durable job records, zero unfinished jobs,
  zero lease holders and no CUDA compute context. Both databases passed
  SQLite quick check. Tensor Hermes and the MinerU WebUI returned HTTP 200.

The existing raw Ollama API remains reachable independently of the FIFO.
For managed synchronous Tensor Hermes and foreground TTS calls, contention
returns busy and the queued entry points provide durable FIFO admission.
Long Qwen replies can still hit the existing response deadline, as 225 did.
Physical keyboard-wake acceptance during a running model and a full-host
reboot were outside the live acceptance. Fixture tests cover resumed-user
state and changed Linux boot identity.

## Deployment and rollback

Implementation revisions are `ea15cef`, `b1b5030` and `70cb52c`. The final
display regression is `e0af15b`. The guarded Tensor installer deployed the
queue, lease, lifecycle guard, systemd adapter, embedding worker and native
PDF adapter under `~/.local/share/tensor-gpu/`, the visual standby and
VRAM purge modules under `~/.local/share/tensor-control/`, the Tensor Hermes
admission plugin, the root-owned broker, the three service drop-ins and
their manuals. The deployment manifest records the checked paths and digests.

For rollback, pause the existing queue and let the active workload drain.
Confirm the lease is empty and acquire the existing worker lock before
stopping the transient worker. Prepare an isolated rollback checkout at
`4764ebe`, using the prior live lease and systemd adapter blobs from
`ecca203` on the Tensor Stage 3 branch. Use the current manifest's deployed
digests to guard exact replacement targets. Use the initial deployment
manifest at `ea15cef` for the predeployment digests. Remove the three
scheduler drop-ins only if they still match the deployed digests, reload the
user manager and restart the affected WebUI and Tensor Hermes gateway when
drained. Preserve both SQLite databases, the staged payloads, receipts,
model files and published results. With the previous worker, GPU PDF
dispatch again requires its historical WebUI maintenance window.
