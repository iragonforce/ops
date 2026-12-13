#!/usr/bin/env bash
# Guarded, reversible Tensor standby deployment. No GPU jobs are started.
set -euo pipefail
[[ "${1-}" == --install ]] || { printf 'Usage: %s --install\n' "$0" >&2; exit 64; }
[[ $(id -u) -eq 1000 ]] || { printf 'Refusing install outside Tensor desktop UID 1000\n' >&2; exit 1; }
[[ $(hostname -s) == tensor ]] || { printf 'Refusing install outside tensor\n' >&2; exit 1; }

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$script_dir/../.." && pwd)
[[ $(git -C "$repo" branch --show-current) == fix/gpu-exclusive-wake-restore ]] || {
  printf 'Expected fix/gpu-exclusive-wake-restore branch\n' >&2; exit 1;
}
[[ -z $(git -C "$repo" status --porcelain) ]] || {
  printf 'Repository has uncommitted changes; refusing deploy\n' >&2; exit 1;
}
control="$HOME/.local/share/tensor-control"
run="/run/user/$(id -u)"
[[ -d "$control" && -f "$control/visual-standby.py" ]] || {
  printf 'Installed Tensor standby directory not found\n' >&2; exit 1;
}
# Require the real scheduler adapter to exist: deploying only the GUI layer
# while the compute adapter remains on unsafe old code is not a live test.
mapfile -d '' adapters < <(find "$HOME/.local/share" -maxdepth 7 -type f -name tensor-gpu-systemd-adapter.py -print0)
if (( ${#adapters[@]} != 1 )); then
  printf 'Expected one installed tensor-gpu-systemd-adapter.py, found %d\n' "${#adapters[@]}" >&2
  printf 'No files were changed. Run: find ~/.local/share -name tensor-gpu-systemd-adapter.py\n' >&2
  exit 1
fi

sources=(
  "hosts/tensor/files/.local/share/tensor-control/visual-standby.py"
  "hosts/tensor/files/.local/share/tensor-control/gpu-app-session.py"
  "hosts/tensor/files/.local/share/tensor-control/gpu-app-restore.py"
  "hosts/tensor/files/.local/share/tensor-control/gpu-app-checkpoint.py"
  "hosts/tensor/files/.local/share/tensor-control/gpu-window-layout.py"
  "hosts/tensor/files/.local/share/tensor-control/vram_purge.py"
  "shared/scripts/tensor-gpu-systemd-adapter.py"
  "shared/scripts/tensor-gpu-wallpaper-systemd.py"
)
destinations=(
  "$control/visual-standby.py"
  "$control/gpu-app-session.py"
  "$control/gpu-app-restore.py"
  "$control/gpu-app-checkpoint.py"
  "$control/gpu-window-layout.py"
  "$control/vram_purge.py"
  "${adapters[0]}"
  "$HOME/.local/lib/tensor-gpu/tensor-gpu-wallpaper-systemd.py"
)
for i in "${!sources[@]}"; do
  src="$repo/${sources[i]}"
  dst="${destinations[i]}"
  [[ -f "$src" && -d $(dirname "$dst") ]] || {
    printf 'Missing source or destination directory: %s\n' "$src" >&2; exit 1;
  }
  [[ ! -L "$dst" && ( ! -e "$dst" || -f "$dst" ) ]] || {
    printf 'Refusing symlink or nonregular destination: %s\n' "$dst" >&2; exit 1;
  }
  /usr/bin/python3 - <<'PY' "$src"
import pathlib, sys
p = pathlib.Path(sys.argv[1])
compile(p.read_bytes(), str(p), 'exec')
PY
done

mkdir -p -m 700 "$HOME/.local/state/tensor-gpu-deploy-backups"
backup=$(mktemp -d "$HOME/.local/state/tensor-gpu-deploy-backups/standby-XXXXXXXX")
chmod 700 "$backup"
for i in "${!destinations[@]}"; do
  dst="${destinations[i]}"
  if [[ -f "$dst" ]]; then
    cp -a -- "$dst" "$backup/$i"
  else
    : > "$backup/$i.absent"
  fi
done

# Serialize with standby transitions; never replace code mid-recovery.
exec 9>"$run/tensor-visual-standby.lock"
flock -x -w 10 9 || { printf 'Standby lock busy; no installation performed\n' >&2; exit 1; }
[[ ! -e "$run/tensor-visual-standby.json" ]] || {
  printf 'Tensor is in standby/recovery; no installation performed\n' >&2; exit 1;
}

rollback() {
  local rc=$?
  trap - EXIT
  if (( rc != 0 )); then
    for i in "${!destinations[@]}"; do
      if [[ -f "$backup/$i" ]]; then
        cp -a -- "$backup/$i" "${destinations[i]}"
      elif [[ -f "$backup/$i.absent" ]]; then
        rm -f -- "${destinations[i]}"
      fi
    done
    printf 'Deploy failed (exit %d); previous files restored from %s\n' "$rc" "$backup" >&2
  fi
  exit "$rc"
}
trap rollback EXIT
for i in "${!sources[@]}"; do
  dst="${destinations[i]}"
  temp=$(mktemp "${dst}.stage-XXXXXXXX")
  install -m 0755 -- "$repo/${sources[i]}" "$temp"
  mv -f -- "$temp" "$dst"
  cmp -s -- "$repo/${sources[i]}" "$dst" || {
    printf 'Installed content does not match Git: %s\n' "$dst" >&2; exit 1;
  }
done
printf 'STAGED %d files; no jobs or restart triggered. Rollback backup: %s\n' "${#sources[@]}" "$backup"
