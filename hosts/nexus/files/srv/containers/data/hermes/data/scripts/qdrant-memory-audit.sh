#!/bin/sh
# Run a bounded source-verified review in the existing Hermes cron job.
set -eu
case "${1-}" in
    -h|--help)
        printf '%s\n' 'Usage: qdrant-memory-audit.sh' \
            'Resume the private Qdrant audit checkpoint using the published Ops ref and Hydrogen High.'
        exit 0
        ;;
    '')
        ;;
    *)
        printf '%s\n' 'Unexpected argument. Use --help.' >&2
        exit 2
        ;;
esac
export HOME=/opt/data
export AGY_CLI_PATH=/opt/data/.local/bin/agy
export QDRANT_MEMORY_QDRANT=http://qdrant:6333
export QDRANT_MEMORY_OPS=/opt/data/workspace/ops
export QDRANT_MEMORY_STATE=/opt/data/state/qdrant-memory
exec /usr/bin/python3 -Bu /opt/data/workspace/ops/shared/scripts/qdrant-memory.py audit --limit 128 --model-limit 24 --new-cycle
