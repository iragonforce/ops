#!/usr/bin/env bash
# Apply only the tested CraftControl frontend image and its proxy network.
set -Eeuo pipefail
[[ $# == 1 && $1 == --apply ]] || { echo "Usage: $0 --apply" >&2; exit 2; }
[[ $(hostname -s) == nexus && $EUID == 0 ]] || { echo "Run as root on nexus" >&2; exit 2; }

repo=$(cd "$(dirname "$0")/../../.." && pwd)
target=/srv/containers/compose/craftcontrol/compose.yaml
source="$repo/hosts/nexus/files/srv/containers/compose/craftcontrol/compose.yaml"
frontend=craftcontrol-frontend
base=craftcontrol-frontend:0.3.6
patched=craftcontrol-frontend:0.3.6-rosterfix1
ip=172.16.11.7
baseline=510e70c2b3e26ad7ca410f44cce51d02360ca01dd994d93866af2a406259aef9
base_id=sha256:4737c7b012c6518f8576792305dbfbbc2fd19e55adfdde9365e004a60995e0e4
hash() { sha256sum "$1" | cut -d' ' -f1; }
identity() { docker inspect --format '{{.Id}} {{.State.StartedAt}}' "$1"; }
health() { docker inspect --format '{{.State.Health.Status}}' "$1"; }
proxy_ip() { docker inspect --format '{{with index .NetworkSettings.Networks "proxy-backend"}}{{.IPAddress}}{{end}}' "$frontend"; }
compose() { docker compose -p craftcontrol --project-directory "$(dirname "$target")" -f "$target" "$@"; }
guard() { python3 "$repo/shared/unified/bin/install.py" --repo "$repo" --target "$target" "$@"; }
await_health() {
    for ((i=0; i<45; i++)); do
        if [[ $(health "$frontend") == healthy ]]; then return 0; fi
        sleep 2
    done
    return 1
}
probe() {
    docker exec nginx-proxy-manager curl -fsS --max-time 5 \
        "http://$1:8080/healthz" >/dev/null
}
api_code() {
    docker exec nginx-proxy-manager curl -sS --max-time 5 -o /dev/null \
        -w '%{http_code}' "http://$1:8080/api/players"
}
image_blob() {
    docker run --rm --network none --pull never --entrypoint cat "$patched" \
        "/usr/share/nginx/html/static/js/$1" | git hash-object --stdin
}

exec 9>/run/lock/craftcontrol-frontend-deploy.lock
flock -n 9
echo "=== PREFLIGHT ==="
[[ -f $target && ! -L $target && $(hash "$target") == "$baseline" ]]
[[ $(docker inspect --format '{{.Image}}' "$frontend") == "$base_id" ]]
[[ $(docker image inspect --format '{{.Id}}' "$base") == "$base_id" ]]
[[ $(proxy_ip) == "$ip" ]]
[[ $(health "$frontend") == healthy ]]
[[ $(health craftcontrol-backend) == healthy ]]
[[ $(health minecraft-bedrock) == healthy ]]
backend_before=$(identity craftcontrol-backend)
bedrock_before=$(identity minecraft-bedrock)
frontend_before=$(identity "$frontend")
[[ $(image_blob features/players/workspace.js) == 3701ec3ebab25b0d771a7f84bebfab53c3d264bc ]]
[[ $(image_blob core/state.js) == bdfdd0fe59306135dd4d795ff43c2a6714b0cc0b ]]
patched_id=$(docker image inspect --format '{{.Id}}' "$patched")
[[ $patched_id != "$base_id" ]]
probe "$ip"
before_api=$(api_code "$ip")
case "$before_api" in 200|401|403) ;; *) echo "Unexpected original API response: $before_api" >&2; exit 1;; esac
guard
docker compose -p craftcontrol --project-directory "$(dirname "$target")" -f "$source" config --quiet
desired=$(hash "$source")

echo "=== PROTECTED RECOVERY ==="
umask 077
mkdir -p /var/backups/homelab/craftcontrol
recovery=$(mktemp -d /var/backups/homelab/craftcontrol/rosterfix.XXXXXXXX)
cp -a -- "$target" "$recovery/compose.yaml"
printf '%s\n' "$base_id" >"$recovery/frontend-image"
printf '%s\n' "$ip" >"$recovery/proxy-ip"
echo "Recovery: $recovery"
armed=1
rollback() {
    local rc=$?
    trap - EXIT
    if (( armed )); then
        echo "FAIL: frontend deployment; attempting targeted rollback" >&2
        set +e
        actual=$(hash "$target")
        if [[ $actual == "$desired" ]]; then
            restore=$(mktemp "$(dirname "$target")/.craftcontrol-rollback.XXXXXXXX")
            if ! cp -a -- "$recovery/compose.yaml" "$restore" || ! mv -f -- "$restore" "$target"; then
                echo "ROLLBACK FAILED: restore Compose from $recovery" >&2
                exit 1
            fi
        elif [[ $actual != "$baseline" ]]; then
            echo "ROLLBACK BLOCKED: unexpected Compose drift; recovery at $recovery" >&2
            exit 1
        fi
        if [[ $(identity "$frontend" 2>/dev/null) != "$frontend_before" ]]; then
            if ! compose up -d --no-deps --no-build --pull never --force-recreate "$frontend"; then
                echo "ROLLBACK FAILED: original image recreation" >&2
                exit 1
            fi
        fi
        if [[ $(proxy_ip) != "$ip" ]]; then
            if [[ -n $(proxy_ip) ]]; then
                docker network disconnect proxy-backend "$frontend" || exit 1
            fi
            docker network connect --ip "$ip" proxy-backend "$frontend" || exit 1
        fi
        if await_health && probe "$ip" &&
           [[ $(docker inspect --format '{{.Image}}' "$frontend") == "$base_id" ]]; then
            echo "PASS: original frontend restored"
        else
            echo "ROLLBACK FAILED: verify recovery at $recovery" >&2
            exit 1
        fi
        [[ $(identity craftcontrol-backend) == "$backend_before" &&
           $(identity minecraft-bedrock) == "$bedrock_before" ]] ||
            echo "WARNING: backend or Bedrock identity changed; investigate separately" >&2
    fi
    exit "$rc"
}
trap rollback EXIT

echo "=== APPLY GUARDED COMPOSE ==="
[[ $(hash "$target") == "$baseline" ]]
guard --apply
[[ $(hash "$target") == "$desired" ]]
compose config --quiet
echo "=== RECREATE FRONTEND ONLY ==="
compose up -d --no-deps --no-build --pull never --force-recreate "$frontend"
await_health
[[ $(docker inspect --format '{{.Image}}' "$frontend") == "$patched_id" ]]
[[ $(proxy_ip) == "$ip" ]]
probe "$ip"
probe "$frontend"
[[ $(api_code "$frontend") == "$before_api" ]]
[[ $(identity craftcontrol-backend) == "$backend_before" ]]
[[ $(identity minecraft-bedrock) == "$bedrock_before" ]]
echo "PASS: frontend healthy; NPM hostname and existing IP reachable"
echo "PASS: API response unchanged; backend and Bedrock identities unchanged"
echo "Compose SHA-256: $(hash "$target")"
echo "Frontend image: $patched_id"
echo "=== COMPLETE ==="
armed=0
