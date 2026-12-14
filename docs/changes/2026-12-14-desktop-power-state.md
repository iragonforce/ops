# Desktop power-state variables and independent DPMS wake

Expose visual standby and the lock-only idle override without changing their existing CPU, GPU, RGB, media, or scheduler policies. At 11:19 EST on December 14, 2026, Tensor reported caffeinate on, no visual-standby marker, and two enabled outputs with DPMS off. Previously Ctrl+L did nothing in that combination. The cause of the DPMS-off state was not established.

- Verified: `hosts/tensor/files/usr/local/bin/power-state` exposes `HIBERNATE` and `CAFFEINATE`, delegates writes to the existing desktop commands and accepts setters only from the desktop account. Isolated Bash cases passed for all four mode combinations, a recovery marker, all four dispatch targets, invalid values and observer permission checks.
- Verified: `hosts/tensor/files/etc/systemd/system/power-state.{path,service}` passed `systemd-analyze verify` and both units are enabled. On Tensor, the desktop account toggled caffeinate off and back on through `power-state set`. A separate unprivileged account observed both updates through `/run/power-state/env` without a manual publisher restart. The deployed `hosts/tensor/files/.local/bin/idle-action` selected `lock-manual.sh` with `CAFFEINATE=1`.
- Verified: with `HIBERNATE=0`, the installed Ctrl+L handler (`hosts/tensor/files/.local/bin/standby-key`) used `desktop.py wake-if-off`. Hyprland's `hyprctl -j monitors` changed both DP-3 and DP-5 from `dpmsStatus=false` to `true`. The same Hyprlock process remained, and the flags stayed `HIBERNATE=0`, `CAFFEINATE=1`.
- Verified: at 11:31:33 EST, an unattended follow-up `hyprctl -j monitors` showed both outputs off again with those same flags. The new handler is a recovery path, not prevention. The Hypridle journal showed no new `Idled` event between the wake test and that follow-up; the DPMS-off caller remains unverified.
- Verified: the scoped Ops installer found no conflicts and read back matching SHA-256 digests for all nine exact targets in `inventory/deployments.json`; Bash syntax, ShellCheck, Python compile and `git diff --check` passed.

## Inspect and recover

Run `power-state`, `hibernate status`, `systemctl status power-state.path`, or `journalctl -u power-state.service -b`. HIBERNATE remains 1 during incomplete recovery and does not represent monitor or hardware state. Assignments set in an ordinary process environment are not control commands; use `power-state set NAME=VALUE`. The runtime view is for inspection, not for sourcing as root.

Rollback: restore the five pre-existing desktop files and manuals by exact target from Ops `6a873cca55a7be1afbf63b414035eacc16cd96ba` after matching the current deployment digests. Then disable and stop `power-state.path` and `power-state.service`, remove only the four new exact targets from this change, and run `systemctl daemon-reload`. No kernel suspend, compositor restart, unlocked desktop, or hardware power policy change was needed.

Not exercised: physical panel illumination, physical keypress delivery, a reboot, or a full hardware standby cycle (which can reclaim GPU allocations). Wallpaper Engine was not changed.
