# Infrastructure operations

## Context and retrieval

- Public `iragonforce/ops` (`consolidate`) is the authoritative infrastructure repository. Its current Git content takes precedence over historical memory and agent assertions.
- Start existing-project and infrastructure investigations with one focused Qdrant `knowledge_search` using `current=true` and `limit=3`. Leave origins unspecified for published Ops documents and verified feature memories. Verify decisive claims against current Git or read-only live evidence before consequential actions. If retrieval fails or coverage is insufficient, continue with targeted Git discovery.
- Use native `session_search` for conversation context. Historical Qdrant records are evidence, not current authority. See `docs/current/hermes-qdrant-memory.md`.
- Consult only task-relevant files in `docs/current/`, `inventory/current.json`, `inventory/deployments.json`, `docs/changes/` and Git history. Use `rg` and `git log` before repeating broad discovery.
- Confirm the execution environment, target host and live state before acting. Use `capture` when persistent diagnostics are needed; keep sensitive logs private.
- Do not automatically load entire documentation files, inventories or historical records.

## Execution and autonomy

- Complete authorized objectives with the smallest maintainable changes. Resolve ordinary implementation blockers independently.
- Prefer existing native Hermes capabilities and infrastructure. Add services, dependencies, schedulers, tools, skills, models or profiles only when justified and within the authorized scope.
- Use available native model delegation for suitable bounded subtasks when it reduces frontier-model consumption without compromising correctness, privacy or reliability. Keep consequential decisions and final verification with the responsible coordinator.
- Escalate genuinely new authorization decisions, destructive operations and material service disruption. Do not repeatedly request approval for routine steps already covered by the task.
- Preserve working integrations, existing notifications and isolation. Keep Mem0 disabled; do not reactivate archived boards or dormant profiles without authorization.

## Remote files from Nexus Hermes

- The shared coordinator's terminal and file tools start in the Hermes Linux container. Use the terminal with `ssh -T -o BatchMode=yes qubit …` for Qubit paths and `ssh -T -o BatchMode=yes tensor …` for Tensor paths. Paths under `/Users/iragonforce`, including `secondBrain`, belong to Qubit.
- For authorized Nexus host operations, use `ssh -T nexus-mgmt health` to verify the existing privileged route, then use its documented dispatcher. These routes are for the shared coordinator.
- Check the remote hostname before editing. Read and edit on the target over SSH, then check the remote file and use `git status --short -- <file>` or `git diff -- <file>` for repository files before reporting success. The local file tools and `HERMES_WRITE_SAFE_ROOT` govern the container filesystem.
- Before `patch` or `write_file`, check every destination, including all paths in a multi-file diff. Never submit a Tensor or Qubit path to the Nexus file writer, even with `device="user"`. For authorized, non-sensitive remote edits, stage only the needed copies under `$TMPDIR` on Nexus, patch those local paths, check for remote drift, transfer via the approved SSH route and verify each remote digest or Git diff. Keep the write boundary and verifier enabled.

## Security and preservation

- Protect services, credentials, data, recovery records, identities, network segmentation and unsaved work.
- Docker access and privileged SSH provide host-level authority, not unrestricted permission.
- Never delete protected data, rotate or revoke credentials, or perform unrelated destructive changes without separate explicit authorization.
- Never expose or commit credentials, private transcripts or sensitive logs. Use existing protected stores and least privilege.
- Never synchronize or overwrite live agent databases, authentication state or sessions.

## Git and deployment

- Use task-specific Git worktrees based on verified remote references. Preserve unrelated dirty changes, unpublished commits and existing worktrees.
- Never merge private `ops-private` history into public `ops`.
- Follow `docs/workflow.md` for deployment conventions, guarded modifications, verification and targeted rollback.
- Preserve ownership and established source-to-deployment mappings.
- Commit and push scoped, verified changes as authorized. Git history is not a backup for live runtime state.
- A GitHub push does not automatically update the Nexus checkout, deployed services or Qdrant index.

## Memory and knowledge lifecycle

- Keep stable preferences in `USER.md` and concise durable pointers in `MEMORY.md`.
- Record verified project decisions, configuration changes and outcomes in Git, using `docs/current/` for current knowledge and `docs/changes/` for historical evidence.
- Allow the existing Qdrant pipeline to index eligible committed documentation. Do not duplicate documentation manually into agent memory.
- Git is the authoritative source of infrastructure knowledge and history. Qdrant provides semantic retrieval of relevant Git-backed information. 
- Use native session search for conversational history. Do not consult legacy or duplicated documentation stores during normal operations. 
- Use project_graph only when explicitly needed.- When retrieved information conflicts with current Git or live observations, verify and correct the authoritative source rather than trusting the embedding.

## Task management and acceptance

- Use native Hermes Kanban and the current boundaries in `docs/current/specialists.md` for durable work.
- Persist objectives, dependencies, Git references, completed checks, blockers and the next action.
- Keep independent work progressing when a dependency is blocked.
- Verify changes through proportionate functional tests, including live checks when warranted. Do not substitute mocks, source inspection or policy compliance for production acceptance.
- Report verified outcomes, remaining limitations and required owner decisions concisely.
