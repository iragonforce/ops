#!/usr/bin/env bash
# Isolated interface-contract tests for three-host rsync mesh.
# No SSH or rsync calls reach real machines.
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
script="$repo/shared/scripts/rsync-mesh-sync.sh"
bash -n "$script"
test_dir="$(mktemp -d)"
trap 'rm -rf "$test_dir"' EXIT
mkdir -p "$test_dir/bin" "$test_dir/home/.ssh"

cat > "$test_dir/bin/id" <<'MOCK'
#!/bin/sh
[ "${1:-}" != -un ] || { echo iragonforce; exit 0; }
exec /usr/bin/id "$@"
MOCK
cat > "$test_dir/bin/hostname" <<'MOCK'
#!/bin/sh
echo "$FAKEHOST"
MOCK
cat > "$test_dir/bin/ip" <<'MOCK'
#!/bin/sh
case " $* " in
  *'192.168.1.3'*)
    if [ "${BAD_TENSOR_ROUTE:-0}" = 1 ]; then
      echo '192.168.1.3 via 192.168.1.1 dev enp1s0 src 192.168.1.2 uid 1000'
    else
      echo '192.168.1.3 dev enp1s0 src 192.168.1.2 uid 1000 cache'
    fi ;;
  *'100.103.67.56'*)
    if [ "${BAD_QUBIT_ROUTE:-0}" = 1 ]; then
      echo '100.103.67.56 via 192.168.1.1 dev enp1s0 src 192.168.1.2 uid 1000'
    else
      echo '100.103.67.56 dev tailscale0 src 100.96.255.81 uid 1000'
    fi ;;
  *) exit 1 ;;
esac
MOCK
cat > "$test_dir/bin/ssh" <<'MOCK'
#!/bin/sh
printf '%s\n' "$*" >> "$MOCK_SSH_LOG"
case " $* " in
  *"${DENY_REMOTE:-__none__}"*) exit 1 ;;
esac
exit 0
MOCK
cat > "$test_dir/bin/rsync" <<'MOCK'
#!/bin/sh
printf '%s\n' "$*" >> "$MOCK_LOG"
MOCK
chmod +x "$test_dir/bin/"*

run_case() {
  local name="$1" host="$2" bad_tensor="$3" bad_qubit="$4" deny="$5" expected="$6"
  local output="$test_dir/$name.out" log="$test_dir/$name.log" ssh_log="$test_dir/$name.ssh.log"
  : > "$log"
  : > "$ssh_log"
  env PATH="$test_dir/bin:$PATH" HOME="$test_dir/home" \
    FAKEHOST="$host" BAD_TENSOR_ROUTE="$bad_tensor" BAD_QUBIT_ROUTE="$bad_qubit" \
    DENY_REMOTE="$deny" MOCK_LOG="$log" MOCK_SSH_LOG="$ssh_log" \
    bash "$script" --dry-run > "$output" 2>&1
  [[ $(wc -l < "$log") -eq $expected ]] || {
    printf 'FAIL %s: expected %s rsync calls\n' "$name" "$expected" >&2
    cat "$output" >&2
    return 1
  }
  if [[ "$expected" -gt 0 ]]; then
    if [[ $(grep -c -- '--dry-run' "$log") -ne $expected ]] ||
       [[ $(grep -c -- 'ProxyCommand=none' "$log") -ne $expected ]] ||
       [[ $(grep -c -- 'HostName=' "$log") -ne $expected ]] ||
       grep -q -- 'id_ed25519_rsync_mesh' "$log"; then
      printf 'FAIL %s: rsync must use SSH host aliases and enforced route\n' "$name" >&2
      cat "$log" >&2
      return 1
    fi
    if grep -v -- 'ProxyCommand=none' "$ssh_log" | grep -q . ||
       grep -v -- 'HostName=' "$ssh_log" | grep -q .; then
      printf 'FAIL %s: SSH preflight transport override missing\n' "$name" >&2
      cat "$ssh_log" >&2
      return 1
    fi
  fi
  printf 'PASS %s: %s rsync calls\n' "$name" "$expected"
}

run_case nexus_all nexus 0 0 '__none__' 4
run_case tensor_to_qubit tensor 0 0 '__none__' 2
run_case qubit_not_tailscale nexus 0 1 '__none__' 2
run_case tensor_not_lan nexus 1 0 '__none__' 2
run_case qubit_ssh_down nexus 0 0 '100.103.67.56' 2

grep -q -- 'iragonforce@tensor:/home/iragonforce/rsync/' "$test_dir/nexus_all.log"
grep -q -- 'iragonforce@qubit:/Users/iragonforce/rsync/' "$test_dir/nexus_all.log"
grep -q -- 'HostName=192.168.1.3' "$test_dir/nexus_all.log"
grep -q -- 'HostName=100.103.67.56' "$test_dir/nexus_all.log"
grep -q -- 'HostName=100.103.67.56' "$test_dir/tensor_to_qubit.log"

grep -q 'SKIP qubit: required LAN/Tailscale route unavailable' "$test_dir/qubit_not_tailscale.out"
grep -q 'SKIP tensor: required LAN/Tailscale route unavailable' "$test_dir/tensor_not_lan.out"
grep -q 'SKIP qubit: SSH, folder or remote rsync unavailable' "$test_dir/qubit_ssh_down.out"
echo 'PASS rsync-mesh interface-contract suite'
