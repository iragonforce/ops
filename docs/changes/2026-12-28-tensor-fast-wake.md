# Tensor: start eligible application recovery at display readiness

Implementation `93c1c63ac6d9b54f4f41c3c3fc35ae57aa34a494` on Ops `6527ee241004d72a8dfa14b90849768672c330c8`. The deployed baseline matched the four scripts on `3278940a44de858460376389572e5d484fd0a885` rather than the earlier partial set on consolidate. Adopted only those recovery helpers and their regression fixtures, not the other branch’s scheduler or reclaim policy.

## Change

- `hosts/tensor/files/.local/share/tensor-control/visual-standby.py` previously waited for lighting before submitting the user worker. The session worker in turn waited for wallpaper before applications. Queue eligible recovery after GPU, CPU, existing wallpaper process and DPMS checks. A boot-, user-, epoch- and marker-bound permission allows the session and layout workers to overlap lighting. A failure retains recovery state for explicit retry. The legacy worker and autostart do not receive this permission.
- `gpu-app-session.py` and `gpu-app-restore.py` require a normal unoccupied lease and confirmed reclamation. Missing journal evidence leaves application windows alone. The worker checks for live replacements and prioritizes visible apps over tray entries. Launch commands are fixed; no session command lines are replayed. A separate btop process does not replace the main Ghostty window. A uniquely identified replacement on the warm Dolphin workspace can be adopted without starting another copy.
- `gpu-window-layout.py` now uses explicit enable/disable rather than accidental floating toggles, restores fullscreen states separately, and checks the connector, workspace and mode after dispatch. For ordinary floating windows it also checks exact position and size, including negative coordinates. Tilings are compositor-owned. Missing outputs, ambiguous windows or apps which do not recreate their previous windows can leave a partial result. No application-internal state or unsaved work is reconstructed.

## Checks

- Python unittest discovery under `shared/tests`, individually with `test_gpu_*.py`, `test_tensor_display_wake.py`, `test_tensor_gpu_systemd_adapter.py`, `test_tensor_vram_purge.py`, `test_tensor_queue_reclamation.py`, `test_tensor_gpu_lease.py`: 142 + 8 + 17 + 10 + 13 + 17 = 207 passing. The tests use isolated state, mock signals and fake desktop, device and lease responses. The new `test_gpu_fast_wake.py` checks timing order, no journal, active lease, failed display/lighting, retries, stale evidence, duplicate protection and placement readback.
- Five offline runs per version on the same runner, using the fast-wake fixture with wallpaper active, 300 ms injected into lighting and 150 ms into wallpaper. Median display callback to first simulated launch request: 483.6 ms before, 28.8 ms after. The simulated manager invoked the worker directly. This proves removal of two serial waits, not a real keypress-to-window time. A syntactic check of 46 generated dispatches passed with `luac -p` without dispatching them.
- A clean detached checkout of the implementation on Tensor passed syntax checks, manual rendering and installer preview. The unified installer updated exactly four scripts and four manual pages while the seat was awake and the existing standby lock held. Second preview: eight unchanged, no pending or conflicting files. All eight SHA-256 digests matched and the three helper CLIs parsed help. No service restart, actual standby, VRAM reclamation, GPU workload or interactive app closure was used.

## Live acceptance on Tensor, December 28

The four installed Python scripts matched implementation `93c1c63` by SHA-256. Repeated the six suites above: 207 passed. Four live cycles used `hibernate enter`, verified both outputs off, then injected the configured Super+L chord via a temporary virtual keyboard. The `standby-key` journal confirmed resume. No screen recording was used.

The test held the queue worker lock to isolate pending work. For each reclamation, a test-only target filter narrowed the installed purge routine to a single disposable Ghostty GPU client, checked by unit, executable, PID and start time. The routine recorded a sent signal and observed exit. Each recovery had one accepted launch, a new process and window, and a completed layout worker. No test changed the installed selection policy.

| Scenario | Both outputs on | First mapped | Exact layout |
| --- | ---: | ---: | ---: |
| No reclaim | 0.216 s | Already open | Unchanged |
| Portrait floating, negative X | 0.159 s | 0.755 s | 0.816 s |
| Landscape floating, active GPU lease | 0.159 s | 5.535 s | 5.535 s |
| Maximized on a different, inactive workspace | 0.223 s | 0.808 s | 0.984 s |

Times are elapsed from injected input to the first matching Hyprland poll, not panel illumination or application content readiness. Compared `hyprctl -j clients` and `monitors` before and after, including workspace, connector, coordinates, dimensions, floating and both fullscreen states. Without reclamation, the original window addresses, processes and focus matched with no launch or layout dispatch. After removing only the probes, all original windows, focus and active workspaces matched. Both wallpaper surfaces returned.

For a comparable dispatch measurement, correlate `power-state`'s `standby-key` resume with the first `gpu-app-launch-*` start in the user journal. Two earlier wakes measured 10.358 and 10.572 s; the two unblocked probe launches measured 0.443 and 0.498 s. The applications and loads were not identical. Cursor placement, lighting and the 15-second display stability check are separate from app launch; the shortcut lock cleared after 19–25 s in these runs.

The busy case used the installed scheduler's job lease and desktop preparation with the same one-client restriction. A bounded PyTorch CUDA network ran 178 forward passes across wake. The session worker started while the GPU remained reserved. The lease release journal event was at 5.014 s; app launch followed 0.244 s later and exact layout 0.521 s later. This did not run the pending FIFO payload or a whole-desktop purge. Application content, arbitrary multi-window reconstruction, exact tiling trees and physical panel latency remain unverified.

## Rollback

To roll back, while awake and without running restore workers, restore only the four script contents from `3278940a44de858460376389572e5d484fd0a885` into a clean task tree with the current deployment manifest. Review the scoped diff, preview exact targets with `shared/unified/bin/install.py --repo ... --target ...`, then apply under the standby lock and verify digests. Reconcile the manual pages and deployment receipts separately. Do not replace the scheduler, lease database, journals or private session state.
