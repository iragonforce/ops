# Tensor: earlier desktop layers and stable window placement — 2026-12-29

Implementation: `9d64e847341767bf6da9827a539336e23ed871b3` on `iragonforce/ops` `consolidate`. This follows [fast wake](2026-12-28-tensor-fast-wake.md). App dispatch was not a measurement of when both bars, backgrounds or final window locations were ready.

## Changes

- `hosts/tensor/files/.local/share/tensor-control/gpu-app-session.py` remembers whether the bar was running. After lease clearance, start a missing bar before app placement; do not restart a survivor. `desktop.py` checks startup admission on the late fallback. A UI-only restore does not authorize app relaunch. Neither the scheduler nor reclamation policy changed.
- `visual-standby.py` asks the resident OpenRGB server for the saved profile, checks colors through a fresh connection and retains the CLI fallback. The display stability guard still runs after early recovery.
- `hosts/tensor/files/.local/bin/wallpaper-engine-sync` polls faster when starting a known selection on an empty output. It rechecks each connector and handles observed link loss separately from a rejected selection.
- `gpu-window-layout.py` distinguishes the Steam library from a startup dialog using a saved role flag, not a stored title. It rechecks the connector and window address across three seconds of stable placement. Only a displaced, peer-free Steam workspace above 18 is eligible for a whole-workspace move. Geometry adjustment skips redundant monitor/workspace moves.

## Checks

- Verified: On Tensor a real shortcut wake after stopping only the bar and supervised wallpaper mapped the bar and background on DP-5 at 1.273 s and 1.628 s, and on DP-3 at 2.089 s and 2.285 s, respectively. These are sampled Hyprland layer times from injected input, including link renegotiation, not panel illumination or pixel measurements. The shortcut finished at 17.937 s including the stability guard.
- Verified: Hyprland client, monitor and focus comparisons across the UI-only cycle found no application loss or placement change. The later window-layout-only correction was tested separately, not exercised by this cycle.
- Verified: An isolated Hyprland instance on a virtual Wayland seat reproduced a wrong floating offset on an inactive dynamic workspace. A redundant same-monitor move switched the client to the active workspace. The corrected candidate and then the installed layout worker both returned `done` after 3.66 s including stability verification. Both read back the exact synthetic DP-5 workspace 20 target at (1443, 210), size 780 × 530. This used a GTK XWayland test window with Steam's class and library role, a synthetic manifest and real compositor dispatch, not a Steam process restart.
- Verified: Seven `unittest` discovery runs under `shared/tests` passed 257 tests: `test_gpu_*.py` (147), `test_tensor_display_wake.py` (8), `test_tensor_gpu_systemd_adapter.py` (17), `test_tensor_vram_purge.py` (10), `test_tensor_queue_reclamation.py` (13), `test_tensor_gpu_lease.py` (17), `test_tensor_gpu_wallpaper*.py` (45). `git diff --check` passed.
- Verified: SHA-256 of all five installed scripts and their five manual pages matched the implementation commit and the Tensor entries in `inventory/deployments.json`. The scoped unified installer preview showed ten unchanged, none pending and no conflicts.

## Inspection and rollback

On Tensor compare `hyprctl -j monitors`, `hyprctl -j layers` and local client placement with the `power-state` and user service journals. Compare input, layer mapping and final placement separately; do not publish client titles, manifests or logs. The checks do not establish arbitrary application memory restoration or physical display latency.

To reverse this change while awake and with no active job or restore, prepare only these five scripts and matching manual pages from `148a189608fbd1eeca3c62398caf0e1383d625a2` in an isolated tree retaining the current deployment manifest. Preview the ten targets with `shared/unified/bin/install.py`, review drift, apply under the standby lock, verify each digest and reconcile receipts. Do not restore queue databases, journals, session state or unrelated desktop configuration.
