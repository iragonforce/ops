#!/usr/bin/env bash
# Tensor is an SSH peer in v2, not a pair coordinator.
set -euo pipefail
[[ $(id -un) == iragonforce && $(hostname -s) == tensor ]] || {
  echo "Run as iragonforce on tensor" >&2; exit 2;
}
mkdir -p "$HOME/rsync"/{nexus,tensor,qubit}
command -v rsync >/dev/null
command -v ssh >/dev/null
echo "STAGED Tensor directories. Old rsync-mesh service unchanged."
