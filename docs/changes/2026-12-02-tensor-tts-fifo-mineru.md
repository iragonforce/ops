# Tensor VoxCPM2 FIFO and MinerU conversion boundary

Production-readiness cards `t_82c44cc6` and `t_e9b50fba` are under
`t_2bc38a7d`. The physical scheduling acceptance at `91bb887` remains closed.

## VoxCPM2 deployment

Commit `3716204` tracks the byte-identical installed launcher and synthesizer.
Tensor runs `90104ea` for the current launcher, synthesizer, queue and worker.
The deployment inventory records the paths and digests. Voice assets, model
cache, protected queue inputs and WAV outputs stay on Tensor.

`tts --queue FILE` stages bounded UTF-8 text. `tts --queue-result JOB_ID`
reports state and the verified owner-only WAV. Foreground and background use
the shared worker lock, then the VoxCPM2 lock, then the existing GPU lease.
Foreground can acquire in USER when ownership and reserve checks pass.
Background claims only the oldest typed job in visual standby. Wallpaper
control belongs to the lease. A result is published only after the child
exits and GPU cleanup succeeds, and output cannot overwrite an existing
file. The installed `tts(1)` describes both paths.

The schema-4 migration preserved all 82 existing job records and returned
`ok` from SQLite quick check. A focused check passed for protected input
deduplication, awake claim denial and malformed WAV rejection.

- In existing visual standby, queued VoxCPM2 at sequence 94 held one lease
  while Qwen 95 stayed pending. Both completed on their first attempts in
  FIFO order. The private mono PCM16 WAV held 215,040 frames at 48,000 Hz
  and contained audio. Qwen returned the expected exact marker.
- After an owner-authorized wake, the original foreground CLI synthesized
  in USER and held the foreground VoxCPM2 lease. It retained an existing
  destination byte-for-byte and wrote a valid suffixed WAV with 122,880 frames
  at 48,000 Hz. The existing dry-run also generated no file.
- Tensor finished awake with zero leases and CUDA compute processes,
  Wallpaper Engine active, and llama.cpp and the transient worker inactive.

## MinerU finding before the maintenance-window acceptance

The later [native MinerU maintenance acceptance](2026-12-02-mineru-maintenance-fifo.md)
resolved the queued path without using the interactive router.

The source-only adapter at `d5ba5e5` already stages PDFs and fences ambiguous
native dispatch before submission. The installed WebUI runs the existing
`mineru-kit webui` and starts a managed local router for its application
lifetime. Gradio conversion uses its own semaphore, calls the native parse
client, and persists native artifacts afterward. The router tracks native
task IDs and releases a routing reservation on terminal state or accepted
cancellation. Those operations do not release the inference model owner.
The installed API server makes one runtime owner per execution store and
releases its cached models from execution-store shutdown. The managed router
stops its local workers on router shutdown or recovery, rather than at an
individual conversion's completion. The installed CLI parse path also calls
a task service.

Sending a staged PDF to that router would not give the FIFO worker exclusion
against new interactive conversions or a way to confirm GPU release after
completion or interruption. Stopping the shared router to free the model
would interrupt the WebUI. No PDF was submitted and no MinerU component was
changed. The prerequisite is a supported task-scoped execution and GPU
release boundary shared by interactive and queued conversions. With that
boundary, reuse the staged adapter's digest and artifact checks, persist the
native task ID, claim the common FIFO head under the caller's existing lock,
and leave an ambiguous submission fenced for native reconciliation.

Production FIFO consumers are embeddings, restricted-broker Qwen and
VoxCPM2 narration. MinerU remains source-only for queue dispatch.

## Targeted rollback

Stop new TTS submissions and let accepted jobs reach terminal state. Verify
zero GPU leases and acquire the queue lock and old inference lock with the
worker idle. Restore the launcher and synthesizer from `3716204` and the
previous worker from `91bb887`. Keep the schema-4 queue executable and live
database. The prior worker cannot dispatch a pending `tts_wav` head, so retain
the current worker while any such job is outstanding. Keep protected job
payloads and results through rollback. No MinerU runtime rollback is needed.
