# Two-stage idle policy (issue #3; staging only)

The normal Tensor desktop keeps scheduler state `USER`. With two Hypridle
listeners, inactivity from last user input behaves as follows:

- `300s`: execute `idle-action lock` (manual Hyprlock lock flow); remain `USER`.
- `600s`: execute `idle-action standby` (requires Hyprlock already running),
  invoking the same `hibernate enter` script as the terminal command; transition
  into `IDLE` only after the standby controller finishes its own checks.
- Both listeners run `idle-media` before dispatch; media, unknown PipeWire
  evidence, caffeinate, and Hypridle inhibitors defer **both** automatic actions.
  A `15s` condition retry rechecks while still idle; user input resets timers.
- Manual `hibernate` is unchanged and is an explicit user action, even during
  automatic idle inhibition.

The `idle-action` and `idle-media` filenames already exist inside the ops
repository. The legacy installed names `tensor-idle-action` and
`tensor-idle-media` are intentionally not removed by this patch; a separate,
reviewed deployment must stage the new helpers, update the installed
Hypridle config, then remove obsolete files only after verifying no references
remain. The caffeinate marker path retains its legacy `lock-only` name solely
for compatibility with the existing `caffeinate` toggle; ON now inhibits both
automatic stages.

## Test scope

Run `python3 -m unittest discover -s shared/tests -p 'test_tensor_idle_policy.py' -v`.
This test fakes `pidof`, Hyprlock, Hibernate, media playback and caffeinate,
never touching a live screen or GPU process. Existing baseline Hyprlock/DPMS
interactions still require issue #8 validation before rollout, particularly
locked-at-300s to standby-at-600s and authentication-safe wake.
