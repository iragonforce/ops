# Nexus Hermes v0.23.6 upgrade rehearsal

The objective is a reversible coordinator upgrade followed by native, read-only specialist delegation. Production remains on `localhost/hermes-agent:v0.21.6-tools-1-quota5` with its existing Compose file and runtime state. The isolated Tensor worker and the Gemini Flash cron job keep their current configuration.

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
