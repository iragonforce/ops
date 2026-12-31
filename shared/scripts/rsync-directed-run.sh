#!/usr/bin/env bash
# Cross-platform launcher for the staged directed rsync implementation.
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
exec python3 "$script_dir/rsync-directed-pairs.py" "$@"
