# Hermes Desktop in Tensor’s Walker launcher

Tensor’s Hyprland `SUPER + space` binding already launches Walker. Added the
XDG application entry at
`hosts/tensor/files/.local/share/applications/com.nousresearch.hermes.desktop`
without changing that binding. It invokes Tensor’s existing user-installed
`hermes desktop` wrapper. The XDG filename matches the installed Hermes
Desktop app ID, so Hermes can refresh the same entry when it manages its
launcher. No new software or service was installed.

On Tensor, `hermes desktop --help` confirmed the command and
`desktop-file-validate` accepted the entry. The deployed file at
`~/.local/share/applications/com.nousresearch.hermes.desktop` matched the
source SHA-256. After refreshing the existing Elephant service,
`elephant query --json 'desktopapplications;hermes;10'` returned `Hermes
Desktop` with the canonical desktop ID and the `start` action. No full GUI
launch or first-run build was attempted. No GPU scheduler changes shipped.

Rollback: remove the matching XDG entry if still needed and restart the
existing `elephant` user service to refresh the application index. Hermes
Desktop may recreate its managed launcher on a later launch.
