# Tensor GPU application restoration — Stage 5 (source only)

## Scope

This is a source-only change on `feat/gpu-app-checkpoint`. It is **not** an
installation or a live wake/purge acceptance result. No background services
have been installed or run on Tensor while preparing this patch.

The earlier stages capture GPU/window/process ancestry before reclamation,
then record pre-signal intent, accepted signals, and observed exits. Stage 4
builds an allowlisted plan from that evidence. Stage 5 implements **bounded
launch dispatch** and the Ctrl+L wake handoff.

- On a successful `hibernate resume`, `visual-standby.py` retains the original
  standby marker's nanosecond epoch before replacing its content. Displays,
  clocks and RGB recover via the existing steps. After releasing the standby
  lock, a verified checkpoint+journal creates a private wake request and
  schedules a transient `gpu-app-restore-<epoch>` systemd user service.
- The transient worker retries after 10 seconds if the lease is still active
  or the compositor is not available; new durable GPU admissions remain denied
  while the controller is awake. An empty later wake supersedes an older one.
- When the lease DB is exactly `normal` with zero holders, the desktop is
  awake, Hyprland responds, and the original owning PID has verified exit,
  only a fixed allowlist can be dispatched: `ghostty`, `zen-browser`, and
  `Telegram`. Launches are separate transient systemd user services, not
  children of the transient restore worker.
- Before each launch, a private dispatch record marks the application group
  attempted. A crash, timeout, or ambiguous `systemd-run` response never
  triggers an automatic duplicate launch. A new existing window of the same
  class also vetoes relaunch.
- The Hyprland session-start source uses the read-only `--startup-admit` gate
  to suppress its ordinary automatic startup apps while the standby marker
  exists or any managed GPU lease is unresolved. This is important if the
  compositor's seat supervisor restarts it during GPU reclamation.

## Non-goals and limitations

- No arbitrary `argv` or application window title is replayed. Browser tabs,
  unsaved data, terminal shell state, multiple windows, and exact workspace
  positions are **not** recovered by this stage; those depend on the app's own
  session handling and future placement work.
- Electron GPU helper PIDs, Steam/Steamwebhelper, Proton `explorer.exe`,
  Wallpaper Engine and services, Hyprland, and Xwayland are **never** direct
  relaunch candidates. Bitwarden and ChatGPT require separate vetted policies.
- Crash after sending SIGTERM but before recording successful delivery remains
  ambiguous by design. Such a process is not automatically restored.
- A failed/ambiguous launcher dispatch remains recorded as attempted rather
  than being replayed indefinitely. Manual app startup remains available.
- The startup guard deliberately suppresses automatic apps while lease state
  is unknown. An abnormal compositor restart without a valid checkpoint may
  require manually starting apps after GPU cleanup.
- The existing reclaimer's Hyprland/Xwayland fallback remains unchanged and
  can still restart the compositor. Do **not** activate this feature on a live
  desktop without a separate controlled maintenance-window acceptance test.
- The existing `restore_standby()` independent GPU/CPU/wallpaper/RGB steps have
  not been redesigned. This stage covers application launch authorization.

## Validation

The Stage 4 planner tests plus new Stage 5 tests are strictly synthetic. Tests
inject systemd launch responses, use temporary private evidence directories,
and execute AST-extracted wake functions with fake RGB/display dependencies.
No test issues `hibernate`, `vram-purge`, `nvidia-smi -lgc/-rgc`, or signals
any real desktop application. Run the focused checks in a worktree:

```bash
python3 -m unittest discover -s shared/tests -p 'test_gpu_app_restore*.py' -v
python3 -m unittest discover -s shared/tests -p 'test_gpu_wake_integration.py' -v
python3 -m compileall -q hosts/tensor/files/.local/share/tensor-control shared/tests
bash -n hosts/tensor/files/.config/hypr/scripts/session-start.sh
```

Deployment, live Ctrl+L testing, and actual application relaunch acceptance
remain separate, explicitly approved activities.
