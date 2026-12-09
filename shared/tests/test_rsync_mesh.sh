#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
bash -n "$root/shared/scripts/rsync-mesh-sync.sh"
bash -n "$root/shared/scripts/install-rsync-mesh-nexus.sh"
bash -n "$root/shared/scripts/install-rsync-mesh-tensor.sh"
python3 -m py_compile "$root/shared/scripts/rsync-mesh-engine.py"
python3 "$root/shared/tests/test_rsync_mesh_engine.py" -q
echo "PASS rsync-mesh deletion-aware regression suite"
