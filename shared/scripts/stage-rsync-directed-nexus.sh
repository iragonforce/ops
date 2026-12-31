#!/usr/bin/env bash
# Stage only. Do not stop old rsync-mesh or start new services.
set -euo pipefail
[[ $(id -un) == iragonforce && $(hostname -s) == nexus ]] || {
  echo "Run as iragonforce on nexus" >&2; exit 2;
}
repo="${OPS_REPO:-$HOME/ops-rsync-directed}"
src="$repo/shared/scripts"
base="/usr/local/libexec/rsync-directed"
[[ -f "$src/rsync-directed-pairs.py" && -f "$src/rsync-mesh-engine.py" ]] || {
  echo "Incomplete source checkout: $repo" >&2; exit 1;
}
python3 -c 'import sys; assert sys.version_info >= (3, 9), "Python >=3.9 is required"'
python3 - "$src/rsync-directed-pairs.py" "$src/rsync-mesh-engine.py" <<'PY'
from pathlib import Path
import sys
for name in sys.argv[1:]:
    compile(Path(name).read_text(encoding="utf-8"), name, "exec")
PY
bash -n "$src/rsync-directed-run.sh"
mkdir -p "$HOME/rsync"/{nexus,tensor,qubit}
sudo install -D -m 0755 "$src/rsync-directed-pairs.py" "$base/rsync-directed-pairs.py"
sudo install -D -m 0755 "$src/rsync-mesh-engine.py" "$base/rsync-mesh-engine.py"
sudo install -D -m 0755 "$src/rsync-directed-run.sh" "$base/rsync-directed-run.sh"
sudo install -D -m 0644 \
  "$repo/hosts/nexus/files/etc/systemd/system/rsync-directed.service" \
  /etc/systemd/system/rsync-directed.service
sudo install -D -m 0644 \
  "$repo/hosts/nexus/files/etc/systemd/system/rsync-directed.timer" \
  /etc/systemd/system/rsync-directed.timer
sudo systemctl daemon-reload
echo "STAGED Nexus directed engine. Old rsync-mesh unchanged; new timer not activated."
