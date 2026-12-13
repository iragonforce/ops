# Tensor manual GPU admission without desktop VRAM reclamation

## Behavior

Manual CLI entry points such as `tts "text"` and `mineru-foreground document.pdf`
use a separate exclusive `SchedulerLease` admission path. It works in USER
and IDLE and never calls the desktop VRAM reclaimer, DPMS reblanker, or
Wallpaper Engine stop operation. A no-reclamation admission checks GPU
availability and that an unowned managed llama service is not running. It
does not force an arbitrary loaded model to unload.

Foreground commands take the **existing worker lock**, then the normal
resource-specific locks and the exclusive GPU lease. If another managed
workload is ACTIVE, admission refuses rather than interrupting it. In IDLE,
pending FIFO work is not bypassed; in USER, durable work cannot run until
standby, so the explicit foreground command can proceed. The administrative
queue-pause flag still prevents new interactive admissions.

Background FIFO jobs, embedded agents and queued PDF conversions retain
the current IDLE-only, full-reclamation behavior.

This is a resource *ownership* rule, not guaranteed VRAM. If other desktop
applications use the memory needed by VoxCPM2 or MinerU, CUDA may raise OOM.
No processes are killed, stopped or purged to make space for manual jobs.
The next step would be CPU offload or a manual "free GPU" opt-in, not silent
desktop eviction.

## Boundaries

- The `tts` wrapper already routes foreground work to `tts-foreground`.
- `mineru-foreground` is an explicit, separate foreground command using
  the installed native MinerU parser and normal artifact verification.
  Existing interactive MinerU WebUI remains CPU-only, and queued PDF work
  still uses FIFO.
- Other GPU commands are **not automatically intercepted** just because
  the Unix UID belongs to the desktop user. Integrate them with an explicit
  manual lease entry point to adopt this policy.
- The native MinerU child continues requiring a verified lease belonging
  to its parent process, not an unguarded parser invocation.
- Do not deploy from a public `tensor` snapshot. The authoritative source
  for this patch is `iragonforce/ops`.

## Testing and deployment

Run on an isolated worktree:

```bash
python3 -m unittest discover -s shared/tests -p "test_tensor_*.py" -v
python3 -m py_compile shared/scripts/tensor-gpu-lease.py shared/scripts/tensor-gpu-systemd-adapter.py shared/scripts/tensor_gpu_embedding.py
```

The new tests check foreground USER/IDLE admission, zero desktop reclaim,
no preemption of ACTIVE, readiness failure, and no service commands during
manual checks. **These tests require execution on the checkout; source
publication is not live deployment.**

Before deployment, ensure the FIFO worker is idle, no active lease exists,
and no unexpected local modifications are overwritten. Use the repository's
guarded deployment manifest and update installed worker, lease and adapter
together; preserve private SQLite databases and protected payloads. Do not
reset or rebuild the queue. The new `mineru-foreground` wrapper should only
be installed after the matching scheduler modules are deployed. Verify in
USER with a short TTS sample and a small PDF, confirming no wallpaper
service stop, no VRAM purge, and normal lease release.

Rollback: restore the immediately previous reviewed code revision from Git,
but do not drop or clear existing queue/lease state. Drain active jobs first.

## Live Tensor acceptance (2026-12-13)

- Source syntax checks passed. The isolated comprehensive Tensor suite passed
  **212/212 tests**, including USER/IDLE manual admission, non-reclamation,
  active-lease denial, and unchanged background FIFO behavior. The pre-existing
  SQLite `ResourceWarning` lines did not fail tests.
- Before rollout, Tensor reported `USER`, lease `normal`, zero active
  lease holders and zero running FIFO jobs. The guarded installer preview
  and apply both reported four files `unchanged`, zero pending and zero
  conflicts: live targets were already byte-identical to reviewed Git.
  All four post-install file comparisons succeeded. The changed-file Gitleaks
  scan passed; three unrelated pre-existing findings remain in full-tree
  baseline scanning and need separate review.
- Manual `TTS_STEPS=10 tts ...` exited 0 and saved one WAV using CUDA BF16.
  Wallpaper Engine remained active with unchanged PID 1826 and activation
  timestamp. Scheduler returned to `USER` after inference. Post-run free
  GPU memory was 7,283 MiB. WAV playback/content has not been reviewed.
- Manual `mineru-foreground` processing of a generated one-page PDF exited 0,
  published `markdown.md`, `middle_json.json`, and
  `structured_content.json` with SHA-256 artifact digests under
  `~/.local/share/mineru/output/gradio/input_dbafaadc4af2`. Wallpaper
  Engine remained active with the same PID/activation timestamp; scheduler
  returned to `USER`. Extracted text has not been independently reviewed.
- Both foreground workflows passed actual live execution without observed
  desktop interruption. Destructive background FIFO admission continues to
  be covered by regression tests rather than a new live background purge test.

The guarded deployment manifest records the four live source SHA-256
digests, verified after the source-to-live byte comparisons.

## Compositor-preserving reconciliation (2026-12-13)

After foreground inference had initially passed, the live GPU adapter was
observed at SHA-256 `5254efcbe1c9d2d577a2a5d0b988093836d9d484cf4a4ccbbcfdb51554da2145`,
missing `prepare_manual()`. A targeted live repair restored that method,
yielding SHA-256
`de819ef36d9198b3d6a526b76a6c05c9885762966e6f6b4d0065d48a8e13c486`.
A subsequent direct `tts` invocation successfully produced a WAV on CUDA
BF16, confirming the repaired foreground path.

The **sole remaining diff** from the earlier review branch was the removal
of the Qwen-specific `display_only=True` second reclamation and associated
DPMS reblank call. The live version intentionally retains Hyprland/Xwayland
during IDLE, because the existing Ctrl+L wake action requires a running
compositor. The regular standby client reclaim remains enabled; the
separate display-only eviction must not be brought back accidentally.
The active Ops feature branch was reconciled to the exact live adapter,
and the inventory's `deployed_sha256` now matches that live SHA-256.

The regression test previously expecting a display-only reclaim and
reblank was replaced with a test that requires only the normal reclaim
and explicitly rejects a display dispatch. This **revised test is still
pending execution on Tensor**. Until then, do not imply the previously
reported 212 passed cases validate the latest display-preservation change.

The process that previously changed or deployed the adapter remains unknown.
Neither the SHA-256 comparison nor the Git diff identifies that writer.
