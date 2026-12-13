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
  "shared/scripts/tensor-gpu-wallpaper-arbiter.py"
  "shared/scripts/tensor-gpu-probe.py"
  "shared/scripts/tensor-gpu-restore-mailbox.py"
  "shared/scripts/tensor-gpu-lifecycle-guard.py"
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
  "$HOME/.local/lib/tensor-gpu/tensor-gpu-wallpaper-arbiter.py"
  "$HOME/.local/lib/tensor-gpu/tensor-gpu-probe.py"
  "$HOME/.local/lib/tensor-gpu/tensor-gpu-restore-mailbox.py"
  "$HOME/.local/lib/tensor-gpu/tensor-gpu-lifecycle-guard.py"
)
wallpaper_dir="$HOME/.local/lib/tensor-gpu"
# The guarded service executes directly from .local/lib/tensor-gpu.
# Missing directories may be created by this installer, never by a test.
for i in "${!sources[@]}"; do
  src="$repo/${sources[i]}"
  dst="${destinations[i]}"
  if [[ ! -f "$src" || -L "$src" ]]; then
    printf 'Missing or untrusted source: %s\n' "$src" >&2; exit 1
  fi
  dir=$(dirname -- "$dst")
  if [[ "$dir" != "$wallpaper_dir" && ( ! -d "$dir" || -L "$dir" ) ]]; then
    printf 'Missing or unsafe destination directory: %s\n' "$dir" >&2; exit 1
  fi
  [[ ! -L "$dst" && ( ! -e "$dst" || -f "$dst" ) ]] || {
    printf 'Refusing symlink or nonregular destination: %s\n' "$dst" >&2; exit 1;
  }
  /usr/bin/python3 - <<'PY' "$src"
import pathlib, sys
p = pathlib.Path(sys.argv[1])
compile(p.read_bytes(), str(p), 'exec')
PY
done
# Never follow an unexpected library-directory symlink, including a dangling one.
for dir in "$HOME/.local" "$HOME/.local/lib" "$wallpaper_dir"; do
  [[ ! -L "$dir" && ( ! -e "$dir" || -d "$dir" ) ]] || {
    printf 'Unsafe wallpaper runtime directory: %s\n' "$dir" >&2; exit 1;
  }
  if [[ -d "$dir" ]]; then
    [[ $(stat -c %u -- "$dir") == "$(id -u)" ]] || {
      printf 'Wallpaper runtime directory not owned by user: %s\n' "$dir" >&2; exit 1;
    }
  fi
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

created_lib=false
created_runtime=false
rollback() {
  local rc=$?
  trap - EXIT
  if (( rc != 0 )); then
    for i in "${!destinations[@]}"; do
      if [[ -f "$backup/$i" ]]; then
        cp -a -- "$backup/$i" "${destinations[i]}" || true
      elif [[ -f "$backup/$i.absent" ]]; then
        rm -f -- "${destinations[i]}" || true
      fi
    done
    if [[ "$created_runtime" == true ]]; then rmdir -- "$wallpaper_dir" 2>/dev/null || true; fi
    if [[ "$created_lib" == true ]]; then rmdir -- "$HOME/.local/lib" 2>/dev/null || true; fi
    printf 'Deploy failed (exit %d); previous files restored from %s\n' "$rc" "$backup" >&2
  fi
  exit "$rc"
}
trap rollback EXIT
if [[ ! -d "$HOME/.local/lib" ]]; then
  mkdir -m 700 -- "$HOME/.local/lib"
  created_lib=true
fi
if [[ ! -d "$wallpaper_dir" ]]; then
  mkdir -m 700 -- "$wallpaper_dir"
  created_runtime=true
fi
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
