#!/usr/bin/env bash
# Nexus-coordinated rsync replication: Tensor over LAN; Qubit over Tailscale.
# No --delete: removed files are deliberately not propagated.
set -uo pipefail

if [[ $# -gt 1 || ( $# -eq 1 && ${1:-} != --dry-run ) ]]; then
  printf 'Usage: %s [--dry-run]\n' "$0" >&2
  exit 2
fi

if [[ $(id -un) != iragonforce || $(hostname -s) != nexus ]]; then
  printf 'Run this as iragonforce on nexus only.\n' >&2
  exit 2
fi

root="$HOME/rsync"
state="$HOME/.local/state/rsync-mesh"
key="$HOME/.ssh/id_ed25519_rsync_mesh"

if [[ ! -r $key ]]; then
  printf 'SSH key missing: %s (see docs/current/rsync-mesh.md)\n' "$key" >&2
  exit 1
fi
mkdir -p "$root/.rsync-mesh-conflicts" "$state" || exit 1
exec 9>"$state/lock"
flock -n 9 || exit 0

ssh_opts=(-i "$key" -o BatchMode=yes -o StrictHostKeyChecking=yes
          -o ConnectTimeout=5 -o ConnectionAttempts=1
          -o ServerAliveInterval=15 -o ServerAliveCountMax=2)
ssh_rsh="ssh -i $key -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=5 -o ConnectionAttempts=1 -o ServerAliveInterval=15 -o ServerAliveCountMax=2"
run_id="$(date -u +%Y%m%dT%H%M%S)-$$"
rsync_opts=(-rltp --update --backup --backup-dir=.rsync-mesh-conflicts
            --exclude='/.rsync-mesh-conflicts/' --exclude='.DS_Store'
            --exclude='._*' --itemize-changes --timeout=90 -e "$ssh_rsh")
if [[ ${1:-} == --dry-run ]]; then
  rsync_opts+=(--dry-run)
  printf 'DRY RUN (push results do not simulate earlier dry-run pulls)\n'
fi

# These numeric destinations constrain the transport; never use a Tailscale
# subnet router for the Tensor leg or a LAN address for the Qubit leg.
peers=(tensor qubit)
addresses=(192.168.1.3 100.103.67.56)
paths=(/home/iragonforce/rsync /Users/iragonforce/rsync)
declare -a eligible=(0 0)

route_ok() {
  local peer="$1" addr="$2" route
  route=$(ip -4 route get "$addr" 2>/dev/null) || return 1
  if [[ $peer == tensor ]]; then
    [[ $route == *' src 192.168.1.2 '* && $route != *' via '* && $route != *' dev tailscale0 '* ]]
  else
    [[ $route == *' dev tailscale0 '* ]]
  fi
}

# Phase 1: collect newer files from both peers before distributing anything.
for i in 0 1; do
  peer=${peers[i]}
  addr=${addresses[i]}
  path=${paths[i]}
  if ! route_ok "$peer" "$addr"; then
    printf 'SKIP %s: required LAN/Tailscale route is unavailable\n' "$peer" >&2
    continue
  fi
  if ! ssh "${ssh_opts[@]}" "iragonforce@$addr" \
       "test -d '$path/.rsync-mesh-conflicts' && test -w '$path' && command -v rsync >/dev/null" \
       >/dev/null 2>&1; then
    printf 'SKIP %s: SSH, writable folder or remote rsync unavailable\n' "$peer" >&2
    continue
  fi
  printf 'PULL %s\n' "$peer"
  if rsync "${rsync_opts[@]}" --suffix=".bak-$run_id-from-$peer" \
       "iragonforce@$addr:$path/" "$root/"; then
    eligible[i]=1
  else
    printf 'ERROR %s: pull failed; push disabled for this cycle\n' "$peer" >&2
  fi
done

# Phase 2: distribute the newest collected files. --update means a concurrent
# newer edit on a peer will not be overwritten; it is collected next cycle.
for i in 0 1; do
  [[ ${eligible[i]} == 1 ]] || continue
  peer=${peers[i]}
  addr=${addresses[i]}
  path=${paths[i]}
  printf 'PUSH %s\n' "$peer"
  if ! rsync "${rsync_opts[@]}" --suffix=".bak-$run_id-to-$peer" \
       "$root/" "iragonforce@$addr:$path/"; then
    printf 'ERROR %s: push failed; will retry next cycle\n' "$peer" >&2
  fi
done
