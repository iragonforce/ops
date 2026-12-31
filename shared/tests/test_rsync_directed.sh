#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
for script in "$root/shared/scripts/rsync-directed-run.sh" \
              "$root/shared/scripts/stage-rsync-directed-nexus.sh" \
              "$root/shared/scripts/stage-rsync-directed-tensor.sh" \
              "$root/shared/scripts/stage-rsync-directed-qubit.sh"; do
  bash -n "$script"
done
python3 - "$root/shared/scripts/rsync-directed-pairs.py" "$root/shared/scripts/rsync-mesh-engine.py" <<'PY'
from pathlib import Path
import sys
for path in sys.argv[1:]:
    compile(Path(path).read_text(encoding="utf-8"), path, "exec")
PY
python3 -B "$root/shared/tests/test_rsync_directed_pairs.py" -q
echo "PASS directed rsync local regression suite"
