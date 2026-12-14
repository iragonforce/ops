# Tensor wake: keep only the production Quickshell bar

The legacy launcher was running under the idle daemon's cgroup and was the direct parent of Waybar. The wake-time journal also showed the legacy workspace strip starting. The obsolete code was in `hosts/tensor/files/.local/share/tensor-control/desktop.py`, not the Hyprland styling rules. The helper now starts the production user unit without restarting it. The legacy Waybar launcher refuses to run while the production unit is enabled or active; inert legacy files remain for rollback.

- Verified: two consecutive `desktop.py bars` calls left the production `MainPID` unchanged. `qs list --all` found exactly one production configuration, separate from Keycue and notification details, and `hyprctl -j layers` reported three production surfaces and zero Waybar/legacy workspace surfaces after stopping them.
- Verified: `bash -n` accepted `hosts/tensor/files/.config/hypr/scripts/start-waybar.sh`, its live guard returned the retirement message, and no Waybar process appeared. The live Python helper parsed successfully.

A full sleep/wake cycle was not forced. To roll back, restore the prior helper and launcher individually and only re-enable the legacy services if deliberately switching away from the Quickshell bar.
