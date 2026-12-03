# Nexus Hermes v0.23.6 upgrade rehearsal

The objective is a reversible coordinator upgrade followed by native, read-only specialist delegation. The initial rehearsal kept production on `localhost/hermes-agent:v0.21.6-tools-1-quota5`. The production cutover is recorded below. The isolated Tensor worker and the Gemini Flash cron job keep their current configuration.

## Candidate build

The owned Hermes Dockerfile accepts `HERMES_BASE_IMAGE` for separately tagged candidates. Its default remains the existing pinned base. Build the rehearsed candidate from the Ops checkout as follows.

```sh
docker build --pull=false \
  --build-arg HERMES_BASE_IMAGE=nousresearch/hermes-agent:v0.23.6@sha256:1baa7699ef3578af3292b740558f413459adb486b546192367da782877e7d547 \
  --tag localhost/hermes-agent:v0.23.6-tools-1-staging \
  hosts/nexus/files/srv/containers/compose/hermes
```

The candidate reported Hermes `v0.23.6`, upstream `a6d60eda`. The build found all four maintained command-line utilities. The rehearsal gateway had no network connectivity or production bind mounts. SQLite copies of session and Kanban databases were confined to protected Nexus rehearsal storage.

## Verification and deployment gates

- Gateway `/health` reported v0.23.6. The session database and five Kanban board copies passed SQLite integrity checks. The board copies contained 36 tasks. Photon and Qdrant session-close passed the installed plugin doctor. Nine existing Qdrant tests passed. These checks cover local startup, state readability and plugin registration. Live delivery, provider authentication and Qdrant reconciliation require functional checks after a compatible cutover.
- Production image `sha256:42ac9170169cec1bfcba674606ed7127016c84586573f3f3e96a720a0128dca7` passed an isolated smoke check for a deferred quota hold and refusal to replay a terminal call. The v0.23.6 image failed the same probe because it lacks the interactive gateway recovery module. One stored production recovery record is in `review`. The obsolete test fixture is absent. A three-way source comparison found that the upstream turn preparation, startup and webhook receipt paths diverged from the local patch, so replacing those modules with old copies would discard upstream behavior. Production cutover remains gated on compatible recovery.
- In the network-isolated rehearsal only, Advanced Delegation v1.2.0 at `3324bf63c7ac534128c842f2bfbe1d24f73fa8db` registered both native backends. A fixture `profile_routes` request resolved the pinned synthetic model and refused an unlisted profile without a model call. The stock child tool schema retained terminal, file writes, `execute_code` and Tool Search calls. Analyst delegation remains disabled in production until runtime restrictions cover direct and indirect dispatch.
- The installed `agy` CLI reported 1.5.14 and its adapter catalog listed both Gemini families. The isolated-directory synthetic CLI probes did not verify either model. The existing Gemini Flash cron configuration was preserved. No automatic provider routes were enabled.
- On a disposable Kanban board with dispatch disabled, a fresh gateway process recovered a completed card and its pinned Git revision. Re-creating its dependent card with the same idempotency key returned the original card. This verified checkpoint storage and deduplication. An interrupted task resumed by a fresh coordinator remains an acceptance gate.

## Recovery and next action

Production needs no rollback from this rehearsal. Retain the current image and exact deployed Compose as the cutover fallback. Use the existing Hermes quota recovery source and lifecycle tests to check a compatible port on v0.23.6. Require preserved input and route binding, once-only continuation, safe refusal of uncertain effects, approval behavior and Photon delivery before replacing the production coordinator. Then verify analyst restrictions before enabling profiles and verify ordinary Hermes can reach Tensor through the existing isolated handoff. The real Minecraft task, fresh-coordinator recovery acceptance, full entry-point coverage and allowance savings remain pending.

## Compatibility candidate

Build the same pinned v0.23.6 base with `--build-arg HERMES_COMPAT_VERSION=0.23.6` and tag it `localhost/hermes-agent:v0.23.6-tools-1-native-delegation`. The Dockerfile verifies the base version and applies both compatibility patches before building the CLI tools. The original no-override build remains available. The tested local image ID is `sha256:9810bc688b9c2108c17c0dc4fcbcf40fa9781cda266071028b49df37fec3a4dc`. A rebuilt image can have a different image ID and needs the same gates.

- Eighteen quota tests passed in the network-isolated candidate. The port keeps the upstream signed webhook admission and terminal receipt, then defers session finalization while a hold is pending. It rechecks the original input, route, receipt generation, outstanding approvals, and tool effects before dispatch. Tests cover a once-only wake across restart, unknown effects, route and approval changes, interrupted claims, and manual review when an adapter is unavailable. Provider and Photon responses in these tests were controlled fixtures.
- Seven analyst tests passed against the same candidate. A profile child requires an explicit allowed profile and accepts supplied text. The dispatcher, schema, Tool Search, indirect tool path, and resume guards refuse analyst tool access. Real CLI one-shot and TUI entry points delegated to a loopback fixture. In both, the analyst received an empty tool catalog and its forged terminal request produced no marker. The coordinator could still use its terminal. The Git-owned coordinator policy is prepared for future analyst activation.
- The patched gateway passed health, Photon and Qdrant plugin registration, and integrity checks on seven copied databases. The existing quota review row persisted. An isolated rollback to the original image reopened the upgraded copy and preserved that row. The exact deployed Compose preimage is protected at `/var/backups/homelab/hermes/native-delegation/live-compose.yaml` and matches the current file. Use it with the retained old image during rollback. Preserve post-cutover state before any data restore.

The compatibility checks run with `--network none` and no production authentication mounts. The tests under the Compose build context use `pytest` 8.3.5 with `pytest-asyncio` 0.25.1 for quota and `unittest` for analyst restrictions. Mount the pinned plugin checkout at both `/fixture` and `/fixture-plugins` for the analyst tests and use `/opt/hermes/.venv/bin/python` with `/opt/hermes` on `PYTHONPATH`.

This rehearsal left the original image and attached TUI intact until there was a safe cutover boundary.

## Production cutover

On December 3, the owner approved disconnecting the existing TUI. The gateway reported zero active agents. Nexus recreated only the Hermes coordinator on image `sha256:9810bc688b9c2108c17c0dc4fcbcf40fa9781cda266071028b49df37fec3a4dc`. Its Compose differs from the prior live file only in the image and removal of the obsolete quota-test environment setting. The mounts, networks, cron file digest and container IDs of Photon, the browser integration, and the restricted Tensor worker matched preflight.

Live `/health` returned v0.23.6. A normal one-shot on the existing `openai-codex` / `gpt-6-sol` route returned the exact fixture response. The installed Photon and Qdrant plugins passed registration checks, and the installed quota and analyst-policy modules passed a smoke check. The coordinator policy was deployed at its existing path and kept UID 10000 and mode 0600. The existing Gemini cron configuration was preserved. Its latest pre-cutover run had returned HTTP 429, and no scheduled run was forced during cutover.

The old image and protected Compose preimage remain the rollback. The ZFS checkpoint `fast/debian-live@before-hermes-v0236-native-delegation` predates the live recreation. For an image rollback, compare the live Compose against the deployed Git file, restore the protected preimage, and recreate only `hermes`. Preserve intervening writes and recover only the affected paths if a state restore becomes necessary. The protected checkpoint is not an instruction to roll back the whole dataset.

The native installer placed Advanced Delegation in `/opt/data/plugins/advanced-delegation` with `--no-deps --no-enable`. All 40 tracked files matched the reviewed upstream revision `3324bf63c7ac534128c842f2bfbe1d24f73fa8db`. The production config has no selected delegation backend. The existing `agy` login answered its quota endpoint, but the live catalog did not verify the planned model identifiers, and the tool-free Flash and Pro probes returned errors. Production analyst routes stay disabled until a model returns the bounded result through the supported adapter. Actual Photon message delivery, the isolated Tensor handoff, and owner-supplied Minecraft acceptance remain separate gates.
