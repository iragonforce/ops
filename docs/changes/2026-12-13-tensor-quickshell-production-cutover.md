# Tensor bar migration — Waybar/GTK to Quickshell (candidate, 2026-12-13)

**State:** proposed Ops retirement branch, **not merged into `consolidate`**, **not deployed on Tensor**. Do not claim the old bars were removed or a reboot was successful until live verification confirms it.

## Authorized decision

The workstation owner explicitly approved replacing Waybar and the standalone GTK workspace strip with the accepted Tensor Quickshell glass bar as the permanent graphical-login interface, retiring legacy files, and keeping only Git history for rollback (no local timestamped backups or downloaded installers).

The reviewed Quickshell source baseline and opt-in promotion script are in:

- Repository: `iragonforce/tensor`
- Branch: `baseline/quickshell-production-20261213`
- Commit: `f1364594b6df6b76af624aa2ade8f03ceb68f1f7`
- Record: `docs/desktop/quickshell-production-baseline-2026-12-13.md`
- Promotion: `user/.config/quickshell/tensor/scripts/promote-quickshell.sh` (explicit `--apply`, source and old-live hash guards).

## Ops inventory cleanup staged on this branch

This proposed Ops commit retires **20** old `tensor` deployment asset records from `inventory/deployments.json` and deletes their current source files from `hosts/tensor/files` and four generated `man/tensor` manual pages. These are Waybar launcher, Waybar module scripts, legacy GTK workspace strip, old user services, Waybar-local scripts, reload helper and their man pages. Original content is retained in the previous Git commit for history/recovery. The inventory initially contained 1,335 assets; proposed state contains 1,315.

The Ops baseline does **not** yet contain the new Quickshell QML asset tree, service unit, or modified session-start implementation; their complete reviewed source exists at the public Tensor baseline above. Before merging this Ops cleanup into authoritative `consolidate`, register and review source-to-deployment mappings for Quickshell and migrate the known workspace order state, or explicitly record this linked-repository exception in the inventory. Until then, do not run broad Ops installers that could restore the old configuration.

## Cutover invariants

1. At graphical login, Hyprland imports `WAYLAND_DISPLAY` and starts a single `quickshell-bar.service`. It is enabled for `graphical-session.target` and starts after boot login, not from PID 1 before Wayland exists.
2. DP-5 displays only one bar row at y=8. The center Quickshell panel reserves 50 px; the left and right panels do not reserve additional space. DP-3 remains excluded.
3. Preserve system/SSD/network collector units, SSD VFS tracer, GPU display-awake guard, notifications, wallpapers and all unrelated Eww or desktop functionality.
4. Move legacy GTK `~/.local/state/waybar-workspaces/order.json` into `~/.local/state/quickshell/workspace-order.json`; do not silently reset app workspace order.
5. Remove only known, source-verified Waybar/GTK paths and old unit processes after the new Quickshell service starts successfully. Do not `rm -rf` unknown files or package caches; handle `pacman -R waybar` as a separate privileged action after verifying the new bar.
6. A GitHub commit or branch by itself does not deploy to the host. Confirm current live hash, syntax tests, service status, Quickshell runtime logs, window overlap, logout/login and continued telemetry before marking live.

## Remaining action

Run the opt-in promotion on Tensor against the exact public baseline commit; capture status, perform graphical re-login verification, then complete Ops source/inventory consolidation and change the current-state record from candidate to live.

### Live preimage reconciliation

The first on-host cutover stopped in `session-start.sh` preflight (live blob `fff952c8837a8bc08e7f306ab3d5425846338c6b`). That live startup contained GPU startup admission, Keycue overlay, app workspace placement, and Hermes/ChatGPT startup changes missing from the earlier published snapshot. The exact live file is now archived in public Tensor Git branch `archive/tensor-pre-quickshell-session-20261213` at commit `2edf479f21ad00142ea6662cc85737dbc1a1cdb3`. Production is rebuilt from that live preimage with only Waybar launch swapped for the Quickshell user unit; do not revert to the older session-start. The migration remains pending verification.

### Singleton collision follow-up

The first targeted cutover installed source and passed 15 tests, but the Quickshell user unit exited with `An instance of this configuration is already running.`; a prior `qs kill` crashed during ICC screencopy teardown. The linked Tensor baseline now contains an exact-config, owner-checked one-time handoff helper to stop the prior preview, enable the systemd bar and only then stop Waybar/GTK. Host verification and Ops merge remain pending.
