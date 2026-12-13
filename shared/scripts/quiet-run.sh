#!/usr/bin/env bash
# Run a command without success noise; on failure print its diagnostics.
# Usage: bash shared/scripts/quiet-run.sh -- command arg...
# Does not retain logs or echo potentially sensitive command arguments.
set -uo pipefail

if [[ "${1-}" == -- ]]; then shift; fi
if (( $# == 0 )); then
    printf 'quiet-run: missing command\n' >&2
    exit 64
fi

log=$(mktemp "${TMPDIR:-/tmp}/tensor-quiet.XXXXXXXX") || {
    printf 'quiet-run: cannot create temporary log\n' >&2
    exit 1
}
trap 'rm -f -- "$log"' EXIT

if "$@" >"$log" 2>&1; then
    exit 0
else
    status=$?
    printf 'FAILED (exit %d): %s\n' "$status" "${1##*/}" >&2
    tail -n 80 -- "$log" >&2
    exit "$status"
fi
