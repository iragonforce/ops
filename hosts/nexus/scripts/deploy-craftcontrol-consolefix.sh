#!/usr/bin/env bash
set -Eeuo pipefail
[[ $# == 1 && $1 == --apply && $(hostname -s) == nexus && $EUID == 0 ]] || {
    echo "Run as root on nexus with --apply" >&2; exit 2;
}
repo=$(cd "$(dirname "$0")/../../.." && pwd)
target=/srv/containers/compose/craftcontrol/compose.yaml
source="$repo/hosts/nexus/files/srv/containers/compose/craftcontrol/compose.yaml"
backend=craftcontrol-backend
base=craftcontrol-backend:0.1.0
patched=craftcontrol-backend:0.1.0-consolefix1
baseline=f82f9477ddd5c26bcb46133c45320f656d542df791bba76e1b7e12eb2eeb304d
base_id=sha256:ec7e1e9084f885e9ce306173845edded72cd6d6f5cb1f4e5367f0dd52d5cf17d
patched_id=sha256:850bbd14909aded87ae707d4dc26703159b2dbf8eb8216ae2d59cf894b2f538b
hash() { sha256sum "$1" | cut -d' ' -f1; }
identity() { docker inspect --format '{{.Id}} {{.State.StartedAt}}' "$1"; }
health() { docker inspect --format '{{.State.Health.Status}}' "$1"; }
image_id() { docker inspect --format '{{.Image}}' "$1"; }
compose() { docker compose -p craftcontrol --project-directory "$(dirname "$target")" -f "$target" "$@"; }
guard() { python3 "$repo/shared/unified/bin/install.py" --repo "$repo" --target "$target" "$@"; }
await_health() {
    for ((i=0; i<60; i++)); do
        if [[ $(health "$backend") == healthy ]]; then return 0; fi
        sleep 2
    done
    return 1
}
probe() {
    docker exec nginx-proxy-manager curl -fsS --max-time 5 \
        http://craftcontrol-frontend:8080/healthz >/dev/null
}
api_code() {
    docker exec nginx-proxy-manager curl -sS --max-time 5 -o /dev/null \
        -w '%{http_code}' http://craftcontrol-frontend:8080/api/players
}
idle() {
    if systemctl is-active --quiet craftcontrol-backup.service; then
        echo "BLOCKED: scheduled backup running" >&2; return 1
    fi
    docker exec -i "$backend" python - <<'PY'
import sqlite3
with sqlite3.connect("file:/data/manager.db?mode=ro", uri=True) as db:
    active = db.execute("SELECT count(*) FROM server_operations WHERE state NOT IN ('confirmed','failed','divergent')").fetchone()[0]
    if active:
        raise SystemExit(f"BLOCKED: {active} active server operations")
print("PASS: no active server operations")
PY
}
exec 9>/run/lock/craftcontrol-frontend-deploy.lock
flock -n 9
echo "=== PREFLIGHT ==="
[[ -f $target && ! -L $target && $(hash "$target") == "$baseline" ]]
[[ $(image_id "$backend") == "$base_id" ]]
[[ $(docker image inspect --format '{{.Id}}' "$base") == "$base_id" ]]
[[ $(docker image inspect --format '{{.Id}}' "$patched") == "$patched_id" ]]
[[ $(docker run --rm --network none --pull never --entrypoint cat "$patched" /app/src/server/console.py | git hash-object --stdin) == f0bf4b089c92ad3c97b46cbc47b61ee63895c7e7 ]]
for container in "$backend" craftcontrol-frontend minecraft-bedrock; do
    [[ $(health "$container") == healthy ]]
done
[[ $(docker inspect --format '{{.Config.Image}}' craftcontrol-frontend) == craftcontrol-frontend:0.3.6-rosterfix1 ]]
frontend_before=$(identity craftcontrol-frontend)
bedrock_before=$(identity minecraft-bedrock)
backend_before=$(identity "$backend")
probe
before_api=$(api_code)
case "$before_api" in 200|401|403) ;; *) echo "Unexpected original API response: $before_api" >&2; exit 1;; esac
idle
guard
docker compose -p craftcontrol --project-directory "$(dirname "$target")" -f "$source" config --quiet
desired=$(hash "$source")
echo "=== PROTECTED RECOVERY ==="
umask 077
mkdir -p /var/backups/homelab/craftcontrol
recovery=$(mktemp -d /var/backups/homelab/craftcontrol/consolefix.XXXXXXXX)
cp -a -- "$target" "$recovery/compose.yaml"
printf '%s\n' "$base_id" >"$recovery/backend-image"
python3 - "$recovery/manager.db" <<'PY'
import sqlite3, sys
from contextlib import closing
with closing(sqlite3.connect("file:/srv/containers/data/craftcontrol/manager.db?mode=ro", uri=True)) as source:
    with closing(sqlite3.connect(sys.argv[1])) as dest:
        source.backup(dest)
        assert dest.execute("PRAGMA quick_check").fetchone()[0] == "ok"
print("PASS: consistent SQLite recovery copy")
PY
echo "Recovery: $recovery"
armed=1
rollback() {
    local rc=$?
    trap - EXIT
    if (( armed )); then
        echo "FAIL: backend deployment; attempting rollback" >&2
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
        if [[ $(identity "$backend" 2>/dev/null) != "$backend_before" ]]; then
            if ! compose up -d --no-deps --no-build --pull never --force-recreate "$backend"; then
                echo "ROLLBACK FAILED: original backend recreation" >&2; exit 1
            fi
        fi
        if await_health && probe && [[ $(image_id "$backend") == "$base_id" && $(api_code) == "$before_api" ]]; then
            echo "PASS: original backend restored; database left intact"
        else
            echo "ROLLBACK FAILED: inspect $recovery" >&2; exit 1
        fi
        [[ $(identity craftcontrol-frontend) == "$frontend_before" && $(identity minecraft-bedrock) == "$bedrock_before" ]] ||
            echo "WARNING: unrelated container identity changed" >&2
    fi
    exit "$rc"
}
trap rollback EXIT
echo "=== APPLY GUARDED COMPOSE ==="
[[ $(hash "$target") == "$baseline" ]]
guard --apply
[[ $(hash "$target") == "$desired" ]]
compose config --quiet
idle
started=$(date +%s)
echo "=== RECREATE BACKEND ONLY ==="
compose up -d --no-deps --no-build --pull never --force-recreate "$backend"
await_health
[[ $(image_id "$backend") == "$patched_id" ]]
echo "=== VERIFY FRESH PERSISTED GAMERULES ==="
docker exec -i "$backend" python - "$started" <<'PY'
import sqlite3, sys, time
from src.core.schema import GAMERULES
started = float(sys.argv[1])
deadline = time.monotonic() + 90
while True:
    with sqlite3.connect("file:/data/manager.db?mode=ro", uri=True) as db:
        rows = db.execute("SELECT key,value FROM state WHERE kind='gamerules' AND source='bedrock-console' AND updated_at>=?", (started,)).fetchall()
    values = dict(rows)
    missing = set(GAMERULES) - values.keys()
    if not missing:
        break
    if time.monotonic() >= deadline:
        raise SystemExit(f"Missing freshly reconciled rules: {sorted(missing)}")
    time.sleep(2)
for rule, definition in GAMERULES.items():
    value = values[rule]
    if definition["type"] == "boolean":
        assert value in ("true", "false"), (rule, value)
    else:
        int(value)
    print(f"{rule}: {value}")
print(f"PASS: {len(GAMERULES)}/{len(GAMERULES)} freshly reconciled and persisted")
PY
probe
[[ $(api_code) == "$before_api" ]]
[[ $(identity craftcontrol-frontend) == "$frontend_before" ]]
[[ $(identity minecraft-bedrock) == "$bedrock_before" ]]
echo "PASS: frontend proxy, API, and Bedrock unchanged"
echo "Compose SHA-256: $(hash "$target")"
echo "Backend image: $(image_id "$backend")"
echo "=== COMPLETE ==="
armed=0
