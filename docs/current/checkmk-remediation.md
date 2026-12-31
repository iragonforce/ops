# Checkmk and service recovery

## Nexus boot projects

- Verified: On Nexus the explicit boot-project case in `hosts/nexus/files/usr/local/sbin/stack` at `7d68211` uses the existing unprefixed Compose project for both operations. Comparing configured services with running project labels, then starting the failed units and comparing Docker IDs, verified adoption without recreation; startup uses `--no-recreate` and is not a deployment.

## Nexus retained worker

- Verified: On Nexus both `hosts/nexus/files/usr/local/sbin/docker-checkmk` (installed as `blinkwired-docker-checkmk`) and `hosts/nexus/files/usr/local/libexec/checkmk/local-checks.py` check the exact retained pre-handoff Tensor worker for `exited`, not `running`. The live relay produced both expected-state results and separate running-worker results. The rollback requirement is in `docs/changes/2026-12-03-tensor-worker-queue-handoff.md`.

## Notification result interpretation

- Verified: The Nexus Checkmk n8n workflow responds with the final enrichment node, not necessarily the Telegram node. Read-only active workflow inspection and ten successful execution summaries showed the Telegram step reporting sent and the final step reporting acceptance. `hosts/nexus/files/srv/containers/compose/checkmk/compat/nexus_n8n.patch` at `db1d4c1` distinguishes these responses; nine isolated classifier checks passed. Acceptance does not prove end-device receipt.

## Nexus discovery after snapshot inspection

- Verified: On Nexus `cmk --check-discovery nexus` reported temporary `zfsget` filesystems under `.zfs/snapshot/` matching `findmnt -rn -t zfs -o SOURCE,TARGET`. After the two idle inspection mounts were released, `cmk --no-cache --check-discovery nexus` confirmed services and host labels were current without changing inventory. Both snapshots remained present in `zfs list -t snapshot`.
