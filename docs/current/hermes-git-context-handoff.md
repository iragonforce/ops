# Hermes Git milestone handoff

Use this in an ordinary Nexus Hermes session after verifying a separable Ops
milestone with work still to do. Record the result in the existing
`docs/changes/` Markdown record before moving on. Preserve the actual scope,
owner constraints, approvals, verification evidence, and next action. Keep
private evidence in its existing protected store and use non-sensitive
Git-owned references for the checkpoint. Retain the native Kanban completion
path for work that already has a board and linked cards.

Add one fenced block with the following shape. Replace the example values
with the observed milestone. All lists must contain at least one item.
State explicitly when no approval is pending. Use exact whole-line excerpts
from other committed text files as evidence, with one-based line numbers.

````markdown
```json context-handoff
{
  "milestone": "Verified the scheduled backup installation",
  "objective": "Finish the existing backup project",
  "requirements": ["Verify each deployed stage before recording it as complete"],
  "constraints": ["Preserve the existing data"],
  "approvals": ["Only the backup installation is authorized"],
  "verified": ["The installed timer and a verified backup were read back"],
  "evidence": [{"path": "path/to/committed-evidence.md", "line": 12, "text": "Exact committed line"}],
  "outstanding": ["Observe the first scheduled run"],
  "next_action": "Read the timer journal and verify the scheduled result",
  "operation_state": "settled"
}
```
````

Set `operation_state` to `settled` only after verifying the effects and
checking jobs, background commands and approvals. Preserve outstanding
approval boundaries in `approvals`. If an operation may have executed
without a definitive result, reconcile Git and live state before doing it
again. Do not use a checkpoint to discard unresolved evidence.

Publish the commit that adds or updates the record to `iragonforce/ops`
`consolidate`. Refresh `origin/consolidate` in the authoritative
`/opt/data/workspace/ops` checkout. Read the record in a standalone,
foreground terminal call using that ref's full SHA. Keep the Markdown record
within 32 KiB and the checkpoint block within 8 KiB. When the terminal
returns a bounded preview, the plugin can verify its private archive.

```sh
git --no-pager -C /opt/data/workspace/ops show FULL_SHA:docs/changes/RECORD.md
```

The plugin independently checks the configured origin, the local
`refs/remotes/origin/consolidate` tip, the committed record and its citations.
For an eligible request with at least 64 KiB of preceding tool output,
it keeps the original user instructions, inserts the verified checkpoint and
retains everything after the readback. It changes only the provider
request and cache key. The logical session, transcript and protected archives
remain available. The existing guard keeps full context on invalid,
ambiguous or stale receipts, incomplete tool pairs, or visible uncertain
tool outcomes. The check uses the local ref and does not fetch during a
request. If the ref advances, publish and read back a current checkpoint
at the next verified milestone.
