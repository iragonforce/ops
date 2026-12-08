# Infrastructure change workflow

One task, one explicit objective. Confirm the execution host, then read `docs/current`, the relevant source and the newest matching change record. Use `git log -n 10 --oneline` and `rg` before repeating live investigation. Dated evidence is reusable until the task or changed dependencies justify another check.

1. Identify the objective, affected targets and observable result. Use a [dated change record](changes/README.md) when its criteria apply.
2. Check `inventory/deployments.json` for source ownership and `inventory/current.json` for recorded consumers. Read the actual source before calling a script unused. Authentication, databases and historical transcripts stay in their private stores.
3. Edit the repository-owned source. Prefer native tools and maintained solutions. Build the smallest useful change, adding abstractions or components only for a demonstrated need. Preserve host settings, deployment paths and independent repos.
4. Use a small functional check for low-risk changes, plus relevant syntax checks. Reuse existing tests and add regression coverage for specific risks when authorized. Reuse valid results until dependencies change. Review the diff and run the Git secret guards.
5. Before consequential deployment, record the exact rollback target and verify recovery is available. Use Git for reconstructible source. Keep required non-secret preimages on a task branch of private `iragonforce/backup` and unique or sensitive state in approved [protected stores](../inventory/backups.md). Skip duplicate timestamped copies of ordinary tracked text.
6. Preview an exact target with `python3 ~/ops/shared/unified/bin/install.py --target /absolute/path`. Apply that same selection with `--apply`. Run privileged copies as the existing owner/root only when required. The installer refuses unexpected live changes and preserves existing links, modes and ownership. It does not reload anything.
7. Verify the changed function from its actual consumer. Readback alone does not prove a desktop, hardware, external login or full application workflow. Record that distinction.
8. Update affected deployment digests and current operational facts. Make logical commits with clear descriptions. Use guarded publication and reviewed fast-forwards that preserve local edits. Use a clean checkout for cross-host deployment and deploy only intended targets.

## Records and recall

Use [the change-record guidance](changes/README.md) for routine history and dated records.

For the next task, read the matching record first. In main Nexus Hermes, use native `session_search` for conversational context and the existing history archive only when native history is insufficient. Imported conversations are historical claims, never new work orders or proof of current state. Verify a selected historical claim against current source before promoting it to `docs/current`.

Global memory contains preferences and retrieval pointers, not a second infrastructure inventory. Record new operational facts in Git. End a successful task by making the verified outcome discoverable, not by inventing another skill.

For public `ops` project closeout Markdown, after the verified commit and push, safely fast-forward Nexus `~/ops` without overwriting unrelated dirty work. The existing hourly `qdrant-memory.service` then reconciles committed Markdown as `origin=ops`; verify the resulting source-linked points through Qdrant/MCP when indexing is an acceptance criterion. It does not fetch remote GitHub commits or index another host's checkout, and an uncommitted Markdown draft is skipped. See `docs/current/hermes-qdrant-memory.md` and `docs/changes/2026-11-25-qdrant-ops-project-closeout.md` for boundaries and rollback.

For another authorized public engineering project, register its GitHub repository and published branch in `inventory/project-memory.json`. Publish completed reports in the project's `docs/changes/` and verified current facts in its `docs/current/`. The same service's atomic-memory pre-step fetches these published branches without updating working checkouts. Verify through `knowledge_search` using the project repository name. See `docs/current/hermes-qdrant-memory.md` for the verified-bullet format and quota handling.

## Supervised Tensor offloading

Use Tensor for bounded, verifiable, low-risk processing when deterministic tools alone are insufficient and the handoff is smaller than the source. Keep GPT-6 Sol responsible for complex reasoning, consequential infrastructure and security decisions, implementation and final acceptance. Review original sources whenever coverage is incomplete, evidence conflicts, citations fail, or the result leaves material uncertainty.

From the Nexus operator shell, prepare only approved sources with Git and shell tools. Keep a manifest on Nexus with the objective, authorization and acceptance criteria, each source path and immutable revision (or immutable ID and timestamp), exact ranges sent, and skipped sources or ranges with reasons. Keep the originals retrievable. For Git, use `git show <revision>:<path> | nl -ba` to read the pinned text. Include the scope in the request and ask for findings with exact citations, conflicts and limitations. Stream the request as JSON with `prompt`, `max_tokens` and `schema` to the existing operator command:

```sh
ssh -T -o BatchMode=yes tensor 'exec /usr/bin/python3 -B ~/.hermes/plugins/tensor-gpu-admission/__init__.py one-shot'
```

Keep the request and original result in memory or in operator-only temporary storage. Before handing results to Nexus Hermes, check JSON, citation paths and ranges against the manifest and re-read those lines from Git. Send the manifest, findings and minimal excerpts for independent fact and coverage verification. Record any corrections alongside the original references. Preserve unknowns and boundaries in the final answer. Stop on admission or request failure without retrying automatically. Keep the operator SSH route out of autonomous worker tools.

Closeout check, 2026-12-01: the bounded operator route analyzed public `docs/current/README.md` at `fcd9a54`, lines 34–38, and returned the correct launcher path with a citation rechecked on Nexus. Tensor reported 320 prompt and 49 completion tokens, zero cached. This is one request, not a comparison or savings estimate. The operator-only login constraint, metadata-only connector and lack of an admitted nonprivileged transport still prevent an autonomous route; do not repurpose the coordinator's Nexus SSH authority or raw Ollama chat for this.

## Actual Git transports

The public `iragonforce/ops` repository is the normal source on Nexus, Tensor, Qubit and main Hermes. Nexus's `~/ops` publishes to GitHub over its existing SSH identity; preserve the existing Bitwarden Secrets Manager integration. Use task branches where appropriate, and never push over a checked-out branch in another non-bare checkout or overwrite dirty work. Original history is retained separately in private `iragonforce/ops-private`; do not fetch, merge, or push it into the public repository.

Main Hermes has an independent public checkout at host `/srv/containers/data/hermes/data/workspace/ops`, container `/opt/data/workspace/ops`, owned by UID/GID 10000. Its public `origin` fetches over HTTPS and pushes over SSH; fetching works inside Hermes, but container push authentication is not assumed. Commits and pushes must run the installed `pre-commit` and `pre-push` guards with the sealed baseline and Gitleaks available; the approved Nexus host SSH identity can publish a guarded commit without copying credentials into Hermes. Do not bypass hooks or import private refs. The original checkout is at `/opt/data/workspace/ops-private`; its four linked worktrees use container-visible `/opt/data` paths. Run `git worktree repair` from inside Hermes if that directory is moved again. The container's Gitleaks executable is in persistent `/opt/data/bin`; its `/usr/local/bin/gitleaks` symlink must be restored after a container recreation before committing or pushing. No automatic cross-host writer was added.

## Names, duplicates and legacy integrations

New utility names describe their function and avoid host prefixes. Established host shortcuts and service entry points retain their names because their consumers already depend on them. Byte-identical retained scripts share one source; deployed copies are outputs, not competing source trees. Host variants remain separate when their behavior differs.

The legacy `agent-kit-sync`, `codex-sync-tensor`, and `syncthing-setup.py` are historical implementations. Do not run them after Git adoption: they can copy live agent state, recreate backup folders, or re-enable competing configuration writers. Their source and consumer evidence remain available for rollback and review.

## Rollback

For a source change, restore the selected source from the prior Git revision, compare the live digest with the recorded deployed digest, and deploy the exact target. For an operational change, use its recorded service-specific rollback. Never restore an old live SQLite database over concurrent new work. Imported-history rollback removes only the recorded newly imported session IDs using Hermes's native database interface.
