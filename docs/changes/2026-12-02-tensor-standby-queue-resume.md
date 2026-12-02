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
  worker with no intervening
  submission or result poll. The GPU preflight vetoed the claim. The
  desktop still had GPU clients outside the existing ownership rules.
  The free memory observed during the veto was about 9,420 MiB, below
  the 10,200 MiB post-stop reserve floor. The request had zero attempts,
  the lease remained normal with zero owners, and llama.cpp stayed stopped.
- The same Hyprland process survived the USER-to-standby transition.
  No GPU clients were terminated and no memory purge was issued.

## Open acceptance

Fresh physical ACTIVE, return to USER during GPU work, FIFO results and
cleanup require a standby session that passes the existing GPU preflight.
Prior FIFO and cleanup evidence is recorded in
[the durable Qwen rollout](2026-12-02-tensor-durable-qwen.md). MinerU and
background TTS follow physical acceptance.

## Rollback

Restore the visual standby controller and the installed existing queue
worker from `b15011b` after an in-flight job has cleaned up. Verify the
deployed files against `c78b561` first and install only the two files with
the queue worker idle. The queue database and protected job payloads
stay in place. When rolled back, later submit or result calls can start
the transient worker through the previous entry points.
