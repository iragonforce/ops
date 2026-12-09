#!/usr/bin/env bash
# Non-destructive rsync mesh:
# nexus -> tensor over LAN, nexus -> qubit over Tailscale,
# tensor -> qubit over Tailscale. No deletion propagation.
set -uo pipefail

if [[ $# -gt 1 || ( $# -eq 1 && ${1:-} != --dry-run ) ]]; then
  printf 'Usage: %s [--dry-run]\n' "$0" >&2
  exit 2
fi
if [[ $(id -un) != iragonforce ]]; then
  printf 'Run as iragonforce.\n' >&2
  exit 2
fi

host=$(hostname -s)
case "$host" in
  nexus)
    peers=(tensor qubit)
    addresses=(192.168.1.3 100.103.67.56)
    paths=(/home/iragonforce/rsync /Users/iragonforce/rsync)
    ;;
  tensor)
    peers=(qubit)
    addresses=(100.103.67.56)
    paths=(/Users/iragonforce/rsync)
    ;;
  *)
    printf 'Only nexus and tensor run mesh coordinators. Host: %s\n' "$host" >&2
    exit 2
    ;;
esac

root="$HOME/rsync"
state="$HOME/.local/state/rsync-mesh"
# Reuse existing identities selected by ~/.ssh/config (Host tensor/qubit).
# Each transport overrides HostName, ProxyCommand and ProxyJump, so a
# convenience ProxyCommand cannot silently fall back to the wrong network.

mkdir -p "$root/.rsync-mesh-conflicts" "$state" || exit 1
exec 9>"$state/lock"
flock -n 9 || exit 0

ssh_opts=(-o BatchMode=yes -o StrictHostKeyChecking=yes
          -o ProxyCommand=none -o ProxyJump=none
          -o ConnectTimeout=5 -o ConnectionAttempts=1
          -o ServerAliveInterval=15 -o ServerAliveCountMax=2)
# rsync -e is a shell-style command string. Every interpolated address below
# is a fixed literal from the case table, never user input.
run_id="$(date -u +%Y%m%dT%H%M%S)-$$-$host"
rsync_opts=(-rltp --update --backup --backup-dir=.rsync-mesh-conflicts
            --exclude='/.rsync-mesh-conflicts/' --exclude='.DS_Store'
            --exclude='._*' --itemize-changes --timeout=90)
if [[ ${1:-} == --dry-run ]]; then
  rsync_opts+=(--dry-run)
  printf 'DRY RUN: transfers are simulated; subsequent phases do not reflect simulated pulls.\n'
fi

route_ok() {
  local peer="$1" addr="$2" route
  route=$(ip -4 route get "$addr" 2>/dev/null) || return 1
  case "$peer" in
    tensor)
      [[ "$host" == nexus &&
         "$route" == *' src 192.168.1.2 '* &&
         "$route" != *' via '* &&
         "$route" != *' dev tailscale0 '* ]]
      ;;
    qubit)
      [[ "$route" == *' dev tailscale0 '* ]]
      ;;
    *) return 1 ;;
  esac
}

# Phase 1: gather new files from every reachable peer.
declare -a eligible=()
for i in "${!peers[@]}"; do
  peer=${peers[i]}
  addr=${addresses[i]}
  path=${paths[i]}
  if ! route_ok "$peer" "$addr"; then
    printf 'SKIP %s: required LAN/Tailscale route unavailable\n' "$peer" >&2
    continue
  fi
  if ! ssh "${ssh_opts[@]}" -o "HostName=$addr" "iragonforce@$peer" \
       "test -d '$path/.rsync-mesh-conflicts' && test -w '$path' && command -v rsync >/dev/null" \
       >/dev/null 2>&1; then
    printf 'SKIP %s: SSH, folder or remote rsync unavailable\n' "$peer" >&2
    continue
  fi
  printf 'PULL %s\n' "$peer"
  ssh_rsh="ssh -o HostName=$addr -o ProxyCommand=none -o ProxyJump=none -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=5 -o ConnectionAttempts=1 -o ServerAliveInterval=15 -o ServerAliveCountMax=2"
  if rsync "${rsync_opts[@]}" -e "$ssh_rsh" --suffix=".bak-$run_id-from-$peer" \
      "iragonforce@$peer:$path/" "$root/"; then
    eligible[i]=1
  else
    printf 'ERROR %s: pull failed, push disabled for this cycle\n' "$peer" >&2
  fi
done

# Phase 2: push aggregated files. Newer concurrent destination edits are retained.
for i in "${!peers[@]}"; do
  [[ ${eligible[i]:-0} == 1 ]] || continue
  peer=${peers[i]}
  addr=${addresses[i]}
  path=${paths[i]}
  printf 'PUSH %s\n' "$peer"
  ssh_rsh="ssh -o HostName=$addr -o ProxyCommand=none -o ProxyJump=none -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=5 -o ConnectionAttempts=1 -o ServerAliveInterval=15 -o ServerAliveCountMax=2"
  if ! rsync "${rsync_opts[@]}" -e "$ssh_rsh" --suffix=".bak-$run_id-to-$peer" \
      "$root/" "iragonforce@$peer:$path/"; then
    printf 'ERROR %s: push failed, retry on next cycle\n' "$peer" >&2
  fi
done
