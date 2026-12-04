# Nexus Hermes delegation acceptance

Test the owner-supplied Minecraft task only after the owner supplies it. Use the
normal Nexus Hermes entry point, with Codex as coordinator. Freeze comparable
input, source revisions, permissions and acceptance criteria before starting.
Use read-only or disposable counterparts when repeating work would affect the
live Minecraft server. Run one independent continuation fixture at a durable
Kanban and Git checkpoint.

## Entry points

| Surface | Evidence required |
| --- | --- |
| Ordinary CLI and TUI | From a new ordinary session, request a factual analysis without naming a model or delegation mechanism. Observe native dispatch, independently checked evidence, and final coordinator responsibility. Check that the coordinator continues when Tensor reports pending or unavailable. |
| One-shot and resumed sessions | Run the ordinary one-shot entry against the same bounded fixture. Resume a post-activation session and verify its pinned tool schema. Pre-activation sessions may retain their previous tool schema. |
| Gateway and Photon | Check gateway tool advertisement and ask the same bounded question in an authorized ordinary conversation. Confirm the actual result and parent continuation arrive in that conversation. Gateway health and plugin registration cover startup. |
| Plan and approved execution | Confirm read-only planning on an ordinary session. The installed prompt-only plan mode provides no trusted execution-approval callback. Preserve the existing review boundary and leave automatic approved-plan execution unsupported. |
| Scheduled jobs | Confirm each scoped job's actual route, toolset, output and schedule. The native cron runner joins children. Keep ordinary scheduled work on its configured deterministic or approved cheaper path. |

For each applicable surface, record the Hermes image ID, plugin revision,
route, native session or delegated completion proof, outcome, and fallback.

## Route activation and rollback

The December 3–4 rehearsals left Advanced Delegation installed and
disabled. The coordinator prompt now includes durable Kanban checkpoints
and how to handle a Tensor receipt if the route becomes available.
Installed CLI, API-server and Photon toolset resolution already advertises
`delegate_task`. This check did not send a Photon message or run a new
cron execution. New sessions can load the route on activation. Existing
sessions can retain the tool schema they started with.

1. Recover the same queued Tensor fixture through native Hermes when the
   existing FIFO and GPU ownership gates permit it. Verify the cited
   Qwen result and check there was one job and one admitted attempt.
   Gemini requires a passing native tool-free response after upstream
   quota allows the request. Preserve the approved sharing scope.
2. For a passing Tensor route, install its owned profile configuration and
   model provider under `/opt/data/profiles/tensor-analyst`. Its
   `gateway.standalone` setting keeps the analyst out of the shared
   gateway's standalone session and cron roster. Use the owned
   [candidate route settings](../../hosts/nexus/files/srv/containers/compose/hermes/analyst-routes.yaml)
   to merge only the verified profile entries and plugin setting into the
   coordinator's config. Keep the current default model and other
   configuration values. Do not set a default analyst or configure a
   provider fallback. Preserve the private config preimage before the edit.
3. Reload the installed gateway plugins using native plugin activation
   over the gateway control socket. Check registration in the running
   gateway before opening a fresh ordinary session for the acceptance
   prompt. Use the same explicit allowlist to add another route after its
   own gate passes.

For rollback, remove only the added route settings and plugin entry
after matching the live delta. Reload the gateway plugins and remove the
new model profile files only when no session or job relies on them.
Restore the prior tracked `SOUL.md` if the coordinator policy itself
needs to be reverted. Consult the [worker rollback record](../changes/2026-12-03-tensor-worker-queue-handoff.md)
before modifying its isolation or runtime. Preserve the existing FIFO
database and queued jobs.

## Codex allowance comparison

1. Pick comparable deterministic, Git-backed, long-evidence, implementation,
   multi-source, interruption and scheduled-task cases. The supplied Minecraft
   task is the primary quality case. Give both arms the same source and safety
   limits, Codex model and equivalent fresh starting context. Leave the default
   coordinator in place. The baseline uses Codex and deterministic tools with
   analyst delegation unavailable. The comparison uses normal automatic
   routing. Control execution order and distinguish cold and warm cache runs.
2. On the actual Hermes Codex login, take
   `hermes usage --provider openai-codex --json` snapshots before and after
   each arm. Record fetched time, provider, usage-window labels, percentages
   and reset boundaries. Compare deltas only within the same reset window
   and with other account activity excluded or attributed. Bracket the final
   continuation and any retries. If rounding, unrelated traffic, or a reset
   makes a delta ambiguous, report that allowance result as inconclusive.
3. Attribute per-model usage with the read-only Hermes state database after
   its accounting writes drain. Include root sessions, descendant sessions,
   compression segments and any fresh recovery roots from the Kanban card.
   Record noncached input, cache reads, cache writes, output, reasoning and
   API calls independently. Reasoning can be included in output, so keep it
   out of a summed token total. Compare against session totals for any
   unattributed accounting. Provider-account deltas are the allowance measure.
4. Record wall time, specialist latency or queue delay, retries, fallback,
   owner action and the verified acceptance outcome. For local inference
   record completed job count and elapsed GPU workload where available.
   Retain aggregate values and evidence references. Keep raw prompts, private
   source material, and authentication out of acceptance records.

The installed v0.23.6 schema supports this read-only aggregation. Bind the
root and any independent recovery root in place of the two parameters. Use
`NULL` for an unused recovery root.

```sql
WITH RECURSIVE lineage(id) AS (
    SELECT id FROM sessions WHERE id IN (:root, :recovery_root)
    UNION
    SELECT s.id FROM sessions s JOIN lineage p ON s.parent_session_id = p.id
)
SELECT u.billing_provider, u.model, u.task,
       SUM(u.api_call_count) AS calls,
       SUM(u.input_tokens) AS noncached_input,
       SUM(u.cache_read_tokens) AS cache_read,
       SUM(u.cache_write_tokens) AS cache_write,
       SUM(u.output_tokens) AS output,
       SUM(u.reasoning_tokens) AS reasoning
FROM session_model_usage u JOIN lineage l ON l.id = u.session_id
GROUP BY u.billing_provider, u.model, u.task
ORDER BY u.billing_provider, u.model, u.task;
```
