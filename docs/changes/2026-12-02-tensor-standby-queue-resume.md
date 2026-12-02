# Tensor queue wake on visual standby

Milestone `t_03648557` under Hermes readiness parent `t_2bc38a7d`.
Implementation `c78b561` adds one hook to Tensor's existing visual standby
transition. Manual `hibernate enter` and Hypridle reach the same code.
After successful entry and after releasing the standby lock, the hook
invokes the existing FIFO worker's `wake` command. The command checks for
waiting typed work and uses the same transient systemd user unit. The
worker exits when Tensor is awake, leaving pending work durably queued.
A failed desktop recovery keeps its recovery marker and withdraws standby
eligibility. Existing admission, GPU ownership, model shutdown and leases
remain in control of every claim.

## Verification on December 2, 2026

- The changed Python files compiled. A focused transition check confirmed
  the hook is called after the standby lock is released and is skipped
  when entry fails.
- In USER, the synthetic Qwen request stayed pending with zero attempts
  while llama.cpp and the transient worker were inactive. The request
  survived the owner's reboot in the same state.
- The owner authorized a native `hibernate enter` transition. It reached
  visual standby with DPMS off on both displays. It started the transient
  worker with no intervening submission or result poll. The GPU preflight
  vetoed the claim. The
  desktop still had GPU clients outside the existing ownership rules.
  The free memory observed during the veto was about 9,420 MiB, below
  the 10,200 MiB post-stop reserve floor. The request had zero attempts,
  the lease remained normal with zero owners, and llama.cpp stayed stopped.
- The same Hyprland process survived the USER-to-standby transition.
  No GPU clients were terminated and no memory purge was issued.

## Physical ACTIVE acceptance

The owner confirmed the desktop was unused, authorized normal application
closure, and separately authorized the standby and wake cycle. Read-only
inspection initially found Ghostty, Zen, Bambu Studio, Steam and Obsidian
using the GPU. After normal application shutdown, only Hyprland and Xwayland
remained on the GPU. The existing preflight passed with 11,419 MiB free
against the 10,200 MiB post-stop reserve. No process was force-killed, no
memory purge ran, and ownership and reserve settings stayed intact.

- **IDLE:** The existing request at queue sequence 88 began automatically
  after visual standby. No submit or result poll preceded its admission.
- **ACTIVE:** One Qwen lease was reserved. The second Qwen request (sequence
  90) stayed pending with zero attempts.
- **USER:** After wake, the first request was still running with its original
  lease. It finished normally, with the second request still pending and
  the transient worker inactive.
- **FIFO and results:** A later standby ran the intervening normal embedding
  job at sequence 89 before the second Qwen at sequence 90. Sequences 88,
  89, and 90 completed in order on their first attempts. Both Qwen replies
  matched their exact synthetic fixtures, one 100-line response and one
  single-marker response. Both finished with a normal stop.
- **Cleanup:** The immediate check after the second result found that the
  shared lease was still in use during the queue cycle. The final check after
  wake found a normal lease with zero owners, zero broker connections,
  stopped llama.cpp, and an inactive transient worker. The later embedding at
  sequence 91 was still pending with zero attempts on return to USER.

The [durable Qwen rollout](2026-12-02-tensor-durable-qwen.md) supplies the
previous cancellation and recovery evidence. The scheduling gate covers
Qwen and embeddings and records the exact remaining queue coverage below.

## Remaining consumer coverage

**MinerU PDF conversion.** The source-only adapter at `d5ba5e5` already stages
PDFs and verifies native artifacts. The installed WebUI uses its conversion
slot and persists native parse results, but its managed router is scoped to
the WebUI lifecycle. The smallest queue integration is to run the existing
adapter from the shared FIFO worker, using its fenced claim and a native
conversion callback. That callback must return the existing artifact root,
persist the native task ID when available, and retain the lease until
conversion and GPU cleanup are verified. The staged adapter must claim only
the common FIFO head and avoid acquiring the worker lock twice. Keep the
interactive WebUI intact. Before enabling submissions, verify a task-scoped
GPU lifecycle that cannot interfere with interactive conversions. The queue
must keep ambiguous native submissions fenced from automatic replay.

**Background TTS.** Tensor's foreground `tts` launcher serializes VoxCPM2
through its private inference lock and manages Wallpaper Engine directly.
The installed synthesizer is a one-shot CUDA process that publishes WAVs
without overwriting existing files. Reuse it for opt-in background work via
the existing FIFO worker. Give the foreground launcher and background call
the same lock and GPU admission order, keep foreground eligibility during
USER, and make the shared lease the sole wallpaper authority. A background
call should take a protected input file, verify its output, and hold the
lease until the child exits and GPU allocations are gone. Establish Git
ownership of the installed launcher and synthesizer before changing them.
There is currently no deployed MinerU or background TTS queue consumer.

## Rollback

Restore the visual standby controller and the installed existing queue
worker from `b15011b` after an in-flight job has cleaned up. Verify the
deployed files against `c78b561` first and install only the two files with
the queue worker idle. The queue database and protected job payloads
stay in place. When rolled back, later submit or result calls can start
the transient worker through the previous entry points.
