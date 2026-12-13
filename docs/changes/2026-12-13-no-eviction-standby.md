# Stage 7: no automatic desktop eviction for GPU jobs

Tracking: iragonforce/ops#12. Status: source patch, not deployed. Keep
`caffeinate on` on the old single-300-second Hypridle policy until safe
rollout and DPMS/Wallpaper Engine compatibility have been validated.

## Behavior

- `TensorSchedulerBackend.prepare()` no longer stops `wallpaper-engine-sync.service`,
  invokes `vram_purge.reclaim()`, signals user GPU processes, or restarts Hyprland.
- It validates an existing visual-standby epoch and currently free VRAM
  before offering the GPU to the model runtime. At <4096 MiB reported free,
  admission defers. This is only a conservative floor, **not** a promise a
  particular GGUF, TTS model or embedding job will fit. Large tasks may need
  CPU offload or a remote worker. No desktop process is evicted for them.
- Wallpaper/desktop CUDA pids may appear in the NVIDIA compute list; this
  does not authorize killing them. The existing exclusive managed GPU lease
  still serializes jobs.
- `visual-standby.py` skips OpenLinkHub profile mutations when the system
  service is inactive/disabled. It never starts the service implicitly;
  when OpenLinkHub is active, it retains previous Off/default behavior.

## Not covered yet

- The old explicit `vram-purge --max` operator command still supports
  termination; **never run it for routine IDLE or automatic admission**.
  A later change should require a deliberate manual confirmation if retained.
- A Wallpaper Engine PID may survive DPMS off/on but lose its Hyprland layer;
  this is a compositor/surface-lifecycle defect (#10). The present patch
  prevents intentional process eviction but does not guarantee Wayland layer
  survival. Validate PID+starttime and layer presence for DP-3 and DP-5.
- The controller can have a stale `recovering` marker from prior failures
  (#11). Fix epoch durability separately; reboot to reset only after confirming
  safe work state.
- Low-power clock limits while GPU work is ACTIVE still need issue #6.

## Validation before deployment

Run `python3 -m unittest discover -s shared/tests -p 'test_gpu_desktop_preservation.py' -v`
and the complete existing suite. Do **not** deploy directly from this patch.
Review any older test assumptions which deliberately expected wallpaper stops
or SIGTERM/SIGKILL. Test affected workloads with mocks first, then a guarded
live test preserving desktop PID/start-time identities before/after wake.
