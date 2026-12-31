# Nexus service map

Start with the **installed name**. `hosts/nexus/files/` below is a source tree, not a deployable filesystem overlay. Check the [manifest](../../inventory/deployments.json) before assuming a path is installed or its filename is unchanged. For an exception, find the dedicated installer or most recent change record. Use [host operations](host-operations.md) for access and protected state.

## Find the owner

| Installed name or task | Source and caller | First offline check / recovery boundary |
| --- | --- | --- |
| `/usr/local/sbin/stack NAME up\|stop` | [stack](../../hosts/nexus/files/usr/local/sbin/stack) and [preflight](../../hosts/nexus/files/usr/local/lib/stack-preflight.py) ← [stack@.service](../../hosts/nexus/files/etc/systemd/system/stack@.service) | [Boot tests](../../tests/nexus/test_stack.py); keep the script, preflight and project identity together. |
| `/usr/local/sbin/container-routing routes` | [routing](../../hosts/nexus/files/usr/local/sbin/container-routing) ← [service](../../hosts/nexus/files/etc/systemd/system/container-routing.service), [timer](../../hosts/nexus/files/etc/systemd/system/container-routing.timer) and [DNS helper](../../hosts/nexus/files/usr/local/sbin/cloudflare-dns) | [Routing tests](../../tests/nexus/test_container_routing.py); restore the previous script, never replay a migration to repair the timer. |
| `/usr/local/sbin/container-restore` | [restore script](../../hosts/nexus/files/usr/local/sbin/container-restore) ← [restore unit](../../hosts/nexus/files/etc/systemd/system/container-restore.service) | [Recovery semantics](nexus-container-recovery.md); the private selection is separate from Compose boot and monitoring. |
| `blinkwired-docker-checkmk` and the local Docker checks | [CLI source](../../hosts/nexus/files/usr/local/sbin/docker-checkmk) and [local reporter](../../hosts/nexus/files/usr/local/libexec/checkmk/local-checks.py); see [relay boundaries](checkmk-agent-routing.md) | [Reporter fixtures](../../tests/nexus/test_checkmk_container_state.py); preserve both output contracts and the [retained worker](checkmk-remediation.md). |
| `receipt-reconcile.service` | [unit](../../hosts/nexus/files/etc/systemd/system/receipt-reconcile.service) → [receipt-match-reconcile](../../hosts/nexus/files/usr/local/sbin/receipt-match-reconcile) | See [finance](finance.md) and [fixtures](../../tests/finance/). The service writes records; it is not a smoke test. |
| `rsync-mesh.service` | [unit](../../hosts/nexus/files/etc/systemd/system/rsync-mesh.service) → `/usr/local/libexec/rsync-mesh-sync` via the [Nexus installer](../../shared/scripts/install-rsync-mesh-nexus.sh) | [Engine tests](../../shared/tests/test_rsync_mesh_engine.py) and [recovery limits](rsync-mesh.md); do not run a live sync to test a path change. |

From a clean checkout, run `python3 -B -m unittest discover -s tests/nexus -v` for the four Nexus test modules. No Docker daemon, live credentials or host mounts are required. These checks do not verify the installed version.

## Extend an existing feature

1. **Resolve identity.** Match `(host, target)` in the manifest. Trace both the installed and source names with `git grep -nF 'blinkwired-docker-checkmk' -- hosts/nexus man/nexus inventory/deployments.json` (substitute the exact name). Check drop-ins and timers as well as the primary unit.
2. **Choose one owner.** Keep a user-facing command under `usr/local/bin`, administrative entry points under `usr/local/sbin`, private helpers in `usr/local/lib` or `libexec`, units in `etc/systemd/system` and manuals in `man/nexus/`. All paths except the manual are relative to `hosts/nexus/files/`. Reuse `shared/` for genuinely common contracts, not just similarly named functions.
3. **Preserve the deployment contract.** For a new Compose project prefer `hosts/nexus/files/srv/containers/compose/<project>/compose.yaml`. For an existing one retain its filename, project name, ordered overlays, profiles, storage and network identities. Check labels per service; one container's labels are not the project specification. Keep private inputs and runtime data outside Git. See the [DNS alias example](network-dns-tls.md).
4. **Separate lifecycle decisions.** An image deployment, boot adoption, restoring stopped containers and testing readiness are different operations. Do not add a second startup owner or put a new project into a no-recreate exception list by default. Check [storage dependencies](../../hosts/nexus/files/etc/systemd/system/docker.service.d/storage-dependencies.conf) and bind sources first.
5. **Prove and recover.** Add an offline failure case, make the minimum change and rerun the checks. Review the [guarded preview](../workflow.md) on the intended host only when deployment is authorized. Stop on drift. Prepare the previous executable/configuration and any matched image and data before rollout. Verify the actual consumer separately.

## Verified source contracts (not a deployment record)

- Verified: For Nexus `hosts/nexus/files/usr/local/sbin/stack`, `tests/nexus/test_stack.py` exercises the real dispatcher against isolated commands and confirms unsupported actions exit 2 without invoking Docker.
- Verified: For Nexus `hosts/nexus/files/usr/local/lib/stack-preflight.py`, the optimized-Python cases in `tests/nexus/test_stack.py` reject a missing bind or failed address probe before Compose startup.
- Verified: For Nexus `hosts/nexus/files/usr/local/sbin/container-routing`, `tests/nexus/test_container_routing.py` exercises `routes` without PyYAML or a migration snapshot and verifies the mocked namespace and host routes.
- Verified: For Nexus the two Docker reporters in `hosts/nexus/files/usr/local/sbin/docker-checkmk` and `hosts/nexus/files/usr/local/libexec/checkmk/local-checks.py` classify ordinary paused, created and restarting containers as warning and critical respectively in `tests/nexus/test_checkmk_container_state.py`. This characterizes the current policies, not a decision to align them.
- Verified: On the Nexus, Tensor and Qubit source mappings, `tests/nexus/test_inventory.py` confirms the tmux mouse targets in `inventory/deployments.json` share `shared/unified/tmux/mouse-interaction.conf`. This does not assert deployed bytes.

## Nexus production deployment — December 31, 2026

See the [rollout and recovery record](../changes/2026-12-31-nexus-ops-rollout.md) for the exact scope. Use live Checkmk for current health.

- Verified: On Nexus the installed `/usr/local/sbin/stack` and `/usr/local/lib/stack-preflight.py` matched Ops `77bae99` by SHA-256 after guarded deployment. The installed launcher rejected an unsupported action with exit 2; no stack was cycled.
- Verified: On Nexus `/usr/local/sbin/container-routing` matched Ops `77bae99` by SHA-256. After deployment, `container-routing.timer` triggered successful service runs and read-only checks confirmed the source rules, routing tables, tunnel route and host shim routes.
- Verified: On Nexus the installed Checkmk reporters `blinkwired-docker-checkmk` and `local-checks.py` already matched Ops `77bae99` by SHA-256. The rollout reconciled their `inventory/deployments.json` receipts without changing monitoring policy or replacing either reporter.
