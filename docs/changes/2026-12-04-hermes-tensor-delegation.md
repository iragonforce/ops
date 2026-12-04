# Native Tensor delegation on Nexus Hermes

The existing Tensor FIFO completed the previously pending embedding and
Qwen acceptance jobs in sequence, one attempt each. The Qwen result was
recovered in a disposable Hermes v0.23.6 container with networking
disabled and just the existing restricted worker socket mounted. Native
`delegate_task` returned the expected marker and citation from line 4
through `tensor-queue` / `qwen3.8-27b-iq3`. This reused the protected
receipt and did not submit a new job.

Nexus now activates `profile_routes` in the existing pinned Advanced
Delegation plugin. All 40 installed plugin files matched upstream
`3324bf63c7ac534128c842f2bfbe1d24f73fa8db`. The single allowed profile
is `tensor-analyst`, owned by UID 10000 and excluded from the gateway's
independently served profiles. The coordinator still uses
`openai-codex/gpt-6-sol`. The config has no default analyst or alternate
provider. The running gateway reloaded the plugins through its native
control socket without a process restart. The existing coordinator
image remained healthy. Gemini remains deferred behind its own quota
and native result gate.

## Ordinary coordinator evidence

A fresh CLI one-shot used the running production gateway, normal
coordinator configuration and a synthetic read-only incident excerpt.
The coordinator selected native `delegate_task` on its own. The
isolated child reached Qwen, but the model generated 256 tokens and the
broker rejected the incomplete result at its finish-reason guard.
Hermes returned the retry receipt to the coordinator, which continued
with its own deterministic tool and returned a correct cited answer
and the independently checked count of six records. The GPU lease
returned to normal with zero owners. The broker's 256-token bound and
terminal validation stay enforced. A second capped attempt entered the
normal retry backoff. The operator verified the exact synthetic receipt,
FIFO row 119 and protected fixture marker, then used the native cancel
operation before a third attempt. Other queued work stayed in FIFO order.

A shorter prompt let the coordinator use its own deterministic tool and
produced no Tensor submission. A final production one-shot asked for one
short independent specialist check and left the route choice to the
coordinator. It selected `tensor-analyst`. FIFO row 120 completed on
attempt one and Qwen's cited answer reached the coordinator. The
coordinator independently counted six CHECK records, reported that L06
and L08 referred to different ports, and finished successfully. The
session usage store attributed the coordinator turn to
`openai-codex/gpt-6-sol`. This verifies native Tensor evidence delivery
through the ordinary CLI and running gateway. It does not establish
allowance savings or acceptance of every entry point.

## Rollback

The protected live configuration preimage is
`/var/backups/homelab/hermes/native-delegation/config.yaml.before-tensor-profile`.
Its SHA-256 is
`834c87d5e0b32e5b443e6f3776e668a15e9f41a3ddd217512e51a9f6045874a8`.
The activated config SHA-256 was
`2d97c7f62ed3bcffc53a995c81aada6c8317efedd09a6879b4971b4a6fb00ced`.
If the digest still matches, restore that preimage atomically while
preserving owner, mode and ACL, then use the native gateway plugin reload
and verify the Tensor route is absent. If the config changed since
activation, remove only its added allowlist, backend and plugin entry.
Keep the profile directory while a session or job depends on it. The
isolated worker and finished Tensor payloads stay in place. See the
[worker rollback notes](2026-12-03-tensor-worker-queue-handoff.md).

The owner-supplied Minecraft acceptance and matched Codex allowance
measurements are still pending.
