#!/usr/bin/env bash
# Keep the existing service entrypoint while the Python engine manages
# replicated deletion/recreation history and rsync transfers.
set -euo pipefail
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
exec python3 "$script_dir/rsync-mesh-engine.py" "$@"
