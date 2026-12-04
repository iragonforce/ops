# Tensor standby VRAM reclamation

Tensor's owner authorized the existing worker to reclaim VRAM from
desktop applications once the native controller confirms visual standby.
The existing `hibernate` command now reports a standby epoch derived
from its current committed marker. The existing `vram-purge` command
validates that epoch under the controller's lock before each TERM or
KILL. A transition to USER, incomplete recovery, stale epoch or
unavailable lock prevents further signals. The purge targets desktop
NVIDIA clients owned by the desktop UID and preserves the compositor,
desktop recovery dependencies, and managed inference and wallpaper
processes. SwayOSD restarts through its existing Hyprland audio startup
path after desktop wake and GPU FIFO cleanup.

The operator's existing `vram-purge --max` and legacy `--worker` entry
points now use the same standby check and acquire the FIFO and GPU lease
locks before destructive cleanup. The `status` and `--dry-run` modes
remain read-only.

The transient FIFO worker checks its eligible head and the existing
ownership preflight before requesting a purge. It holds both worker and
lease locks during a purge and requires normal ownership with no
holders. An existing SQLite setting records the attempt for the current
head and standby epoch before the first signal. On failure, the worker
logs its cause, checks readiness once more, and leaves the job pending
for the existing wake and broker paths. Repeated requests in the same
standby cannot repeat the purge for that head. The normal claim,
inference, cleanup and recovery paths still control the job. No change
to the queue schema, GPU reserve, service ownership, or suspend behavior
was needed.

## Live checks

- In USER, the guarded purge refused to run. Hyprland, SwayOSD, the browser
  and Steam were still present. A successful controller transition to
  visual standby then woke the existing worker without a new job
  submission or a manual purge.
- The worker found seven eligible desktop GPU clients and reclaimed
  their allocations. Hyprland kept PID 1153. The existing embedding
  at sequence 110 completed at about 06:59:33 EST. Qwen at sequence 111
  entered ACTIVE afterward and completed at about 06:59:51 EST. Each
  job needed one admission attempt. Observed model execution held one GPU
  lease. The fixture's Qwen answer was recovered through the isolated
  Nexus worker using the original receipt. No duplicate row was created.
- Focused tests exercise the USER transition between signals, stale
  epochs, foreign processes, active leases, FIFO ordering, timeout and
  restart handling. The live and fixture evidence cover different
  aspects of the boundary.
- Returning to USER withdrew the previous standby epoch and both purge
  entry points returned exit 3. Hyprland still had PID 1153, and the
  native audio startup path restored SwayOSD. The first wake needed a
  second native DPMS request, so standby recovery now retries once and
  checks that all previously listed displays are awake. A repeated
  live standby/wake cycle showed both displays on and a normal GPU lease
  with zero holders.

## Rollback

Wait for the worker to drain `worker.lock` and the last GPU lease. Roll back
only the named controller, worker and audio startup changes. The
previous deployed worker content is recorded at `3e3009b`. Restore the
original `vram-purge` wrapper from
`~/.local/state/tensor-gpu-queue/vram-purge-pre-standby` after matching
the current source digest. Existing queue records, protected payloads,
and leases stay in place.
