#!/usr/bin/env bash
# Stage only. Never modify loaded launchd agents.
set -euo pipefail
[[ $(id -un) == iragonforce && $(hostname -s) == qubit ]] || {
  echo "Run as iragonforce on qubit" >&2; exit 2;
}
repo="${OPS_REPO:-$HOME/ops-rsync-directed}"
src="$repo/shared/scripts"
base="$HOME/.local/libexec/rsync-directed"
agent="$HOME/Library/LaunchAgents/com.blinkwired.rsync-directed.plist"
[[ -f "$src/rsync-directed-pairs.py" && -f "$src/rsync-mesh-engine.py" ]] || {
  echo "Incomplete source checkout: $repo" >&2; exit 1;
}
command -v python3 >/dev/null
command -v rsync >/dev/null
python3 -c 'import sys; assert sys.version_info >= (3, 9), "Python >=3.9 is required"'
python3 - "$src/rsync-directed-pairs.py" "$src/rsync-mesh-engine.py" <<'PY'
from pathlib import Path
import sys
for name in sys.argv[1:]:
    compile(Path(name).read_text(encoding="utf-8"), name, "exec")
PY
bash -n "$src/rsync-directed-run.sh"
plutil -lint "$repo/hosts/qubit/files/Users/iragonforce/Library/LaunchAgents/com.blinkwired.rsync-directed.plist"
mkdir -p "$HOME/rsync"/{nexus,tensor,qubit} "$base" "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
install -m 0755 "$src/rsync-directed-pairs.py" "$base/rsync-directed-pairs.py"
install -m 0755 "$src/rsync-mesh-engine.py" "$base/rsync-mesh-engine.py"
install -m 0755 "$src/rsync-directed-run.sh" "$base/rsync-directed-run.sh"
install -m 0644 \
  "$repo/hosts/qubit/files/Users/iragonforce/Library/LaunchAgents/com.blinkwired.rsync-directed.plist" "$agent"
echo "STAGED Qubit directed engine. No launchd agent activated."
