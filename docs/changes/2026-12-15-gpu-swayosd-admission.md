# Recognize Tensor's SwayOSD display context at GPU admission

The NVIDIA compute query can report SwayOSD's mixed graphics/compute context. On Tensor the Hyprland audio helper launches it inside the local Wayland session scope, not `swaync.service` or a SwayOSD unit. The prior adapter interpreted that context as unowned and deferred before the wallpaper service could be stopped.

- Verified: `shared/scripts/tensor-gpu-systemd-adapter.py` admits that context only for the exact installed `/usr/bin/swayosd-server`, the desktop UID and an exact session scope verified by logind as the owner's active, local Wayland session on `seat0`. Unknown or unverifiable compute still causes deferral. `hosts/tensor/files/.local/share/tensor-control/vram_purge.py` preserves the SwayOSD process during desktop reclamation.
- Verified: the guarded installer matched both Tensor target digests. The installed `prepare_desktop_compute` ran in real standby and drained only the managed wallpaper service. NVIDIA then reported only the verified SwayNC and SwayOSD contexts with the same PIDs, and the admission check found no unowned compute. The GPU stayed `IDLE`; no job or broader reclaim was run.
- Verified: fifty-one focused admission, reclaim, probe and lease tests passed in both Ops and the Tensor source snapshot. The new cases reject an unexpected binary, nested cgroup, remote session, wrong seat or session type, and inactive session.

The FIFO was paused before deployment to honor the operator's request not to start queued jobs. Pending receipts were unchanged. The hold is not a scheduler fault; resume the existing FIFO only on approval and do not submit replacement receipts.

Rollback while drained: restore the two exact source targets from `69f341f2d011fced49f294f8f94761923f3a5fac` after checking the current deployment digests. Subsequent dispatchers import the restored code. Preserve receipts and the operator's queue setting.
