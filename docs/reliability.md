# Measuring reliability without another telemetry service

Use the existing dated change records for the next ten real infrastructure tasks. Do not fabricate a completed cohort from configuration checks. Use the existing `skill-usage` report for observed skill loads; those counts are neither usefulness nor token savings.

For each task record: objective, matching evidence reused, new investigation commands, elapsed active time when observed, input/output tokens if the runtime supplies them, scope additions, changed assets, checks, regressions/rollbacks, and whether the next task found the result without rediscovery. Missing measures stay unknown.

Acceptance for the ten-task cohort:

- 10/10 tasks have objective, affected host, verification, change record and commit linkage.
- 0 secrets in Git, unsolicited skills, new management services or out-of-scope changes.
- 10/10 consequential changes have a usable rollback recorded before deployment.
- At least 9/10 follow-up recall checks find the relevant verified record within three searches.
- Repeated investigation commands decrease relative to the first three comparable tasks; report counts, not an invented percentage target across incomparable tasks.
- Report every regression and rollback. A target of zero is not proof of zero without observed tasks.

Immediate recall checks cover: each host's role/runtime; Nexus Hermes state location; Git source location; legacy sync hazards; backup restoration path; native imported-session provenance; native search availability; MCP duplication policy; and the newest change record. Verify exact paths and source IDs, without sending an LLM task that could execute old instructions.

## Redesign acceptance gate — 2026-12-01

Parent `t_61ee3491` remains open on `hermes-reliability-closeout`. Independent acceptance continued after the worker blocked. The statuses below describe this closeout, not a completed ten-task cohort.

| Original requirement | Status | Evidence or remaining gate |
| --- | --- | --- |
| Project completion and blocker handling | BLOCKED — OWNER DECISION | Native dependencies and typed `NEED INPUT` persisted; no real worker launched. Authorize an isolation design review or explicitly defer native autonomy. |
| Backups and testing | VERIFIED COMPLETE | Targeted rollback reconstructed and hash-checked from Git; guarded launcher deploy and one scoped monitoring replay; no redundant persistent backups. |
| Context compaction and delegated milestones | PARTIALLY COMPLETE | Fresh launch and rendered context verified; safe cross-worker continuation not exercised. |
| Concise reporting | VERIFIED COMPLETE | Bounded receipts and durable Kanban/Git references; no stage-by-stage report files. |
| Plugins, skills and instructions | PARTIALLY COMPLETE | Default Nexus instructions shortened and verified; closed-chat provider adapter rejects the redundant effort flag. No new plugins or skills. |
| Local and lower-cost inference | BLOCKED — OWNER DECISION | Operator one-shot passed; safe standalone worker transport not available. No comparative token-savings claim. |
| Historical Codex knowledge | PARTIALLY COMPLETE | Three existing imports resolve and match native keyword queries; broad semantic historical recall remains weak. No new unsupported history promoted or archived chats bulk imported. |
| Script, directory and repo conventions | VERIFIED COMPLETE | Scoped worktree, pre-commit/pre-push guards, exact launcher deployment, preserved unrelated Nexus SSH diff and private checkout. Client-side rollout is separate. |
| Checkmk and scheduled-job diagnosis | PARTIALLY COMPLETE | Dependency simulation passed; real Qdrant failed step isolated; enhanced production execution not verified. |
| n8n and Git-managed outcomes | PARTIALLY COMPLETE | Git outcome indexed and retrieved; updated n8n draft source replayed, but existing workflow still runs its previous published version. |

Next: use the existing [specialist approval gate](current/specialists.md) for the worker trust boundary. Independently, an authenticated n8n editor can publish the tested update; see the [workflow and Qdrant evidence](current/hermes-qdrant-memory.md). The ten-task trend cohort and broader archive ingestion are explicitly deferred; neither justifies keeping completed independent changes undeployed.
