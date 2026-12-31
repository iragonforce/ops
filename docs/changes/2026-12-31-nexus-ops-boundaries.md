# December 31, 2026 — Nexus ownership and execution boundaries

**Scope:** Ops repository only. Published source `546353cc92371e4a0e0a034f717883a9fa30c2e0` on `consolidate`, compared with `2333f700e2d82151e41ee92a813b8986e151bdae`. The preceding read-only Nexus checks informed the changes; no installation, container recreation, network change, migration, reboot or service restart was performed.

## What changed

- `d339a1e` — `hosts/nexus/files/usr/local/sbin/stack` rejects malformed invocations before Docker. The isolated regression reproduced an invalid action dispatching `stop` before the fix. The launcher now supplies the selected project to `hosts/nexus/files/usr/local/lib/stack-preflight.py` and uses one explicit model render. Required bind and address checks no longer depend on Python assertions. The same project selection applies to start and stop.
- `b6e2585` — restored `docs/START-HERE.md` as a compatibility pointer, not a second policy document. Corrected the network-alias DNS source for the existing link. Three byte-identical tmux mouse files now share `shared/unified/tmux/mouse-interaction.conf` across Nexus, Tensor and Qubit. No deployed target, policy, mode, baseline or recorded digest changed.
- `b39ed18` — `hosts/nexus/files/usr/local/sbin/container-routing` dispatches recurring repair without loading migration files or PyYAML. Scoped Docker inspection returns only running state and PID. Migration starts reuse one Compose index per invocation. The timer, callers and existing route intent are unchanged.
- `fa3798c` — expanded fixed-address test coverage and captured differing Checkmk severity contracts without changing monitoring policy.
- `546353c` — corrected the root entry points and documented [Nexus service ownership](../current/nexus-services.md) and the [DNS alias](../current/network-dns-tls.md). This map links current source and tests rather than duplicating the deployment manifest.

## Reproduce the source checks

Run from the checkout root:

```sh
python3 -B -m unittest discover -s tests/nexus -v
bash -n hosts/nexus/files/usr/local/sbin/stack
shellcheck hosts/nexus/files/usr/local/sbin/stack
git diff --check 2333f700e2d82151e41ee92a813b8986e151bdae..546353cc92371e4a0e0a034f717883a9fa30c2e0
```

All 16 tests passed. The shell, Python compilation and whitespace checks passed. The offline checks used stubs for service operations; they did not contact Docker or send ARP traffic. A separate read-only check confirmed the filtered Docker output format on Nexus. Comparing both manifests found only four source-field changes, all 1,357 host/target pairs unique and no missing tracked source. Checked 50 relative links across the changed entry points. Gitleaks found no leaks in the five implementation commits. The Git guards passed and `git ls-remote` confirmed the published source revision before this report.

## Limits and recovery

The implementation has not been deployed or benchmarked. The tests do not establish the effective overlay list, physical network behavior or recovery after reboot. Do not use boot adoption to apply changes. Follow [the guarded workflow](../workflow.md) for any separately authorized rollout. Stop on a mismatch with the recorded baseline or deployed digest; never refresh a digest just to permit an overwrite.

For source rollback, revert only the affected logical change and its tests, keeping `stack` and its preflight together. Restore the original tmux source files and manifest pointers together if reverting the inventory change. No live rollback is needed for this repository-only work. A future deployment requires a verified preimage and consumer checks; do not replay the migration modes to recover scheduled routing.
