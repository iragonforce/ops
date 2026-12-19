# Hermes coordinator file access on December 19, 2026

The default Nexus coordinator timed out asking to edit SOUL.md. Both real
files already allowed writes. The deployed file tools separately check
`security.protected_instruction_files` even with ordinary approvals disabled.
A temporary SOUL.md reproduced the refusal without an interactive approver.

Applied the single leaf from `08e7fec` in
[`shared/hermes/nexus-instruction-writes.yaml`](../../shared/hermes/nexus-instruction-writes.yaml)
to the default profile's private `/opt/data/config.yaml`. Preserve all other
keys when merging. This removes the per-write prompt for SOUL.md, AGENTS.md,
CLAUDE.md, .cursorrules and project-local .hermes configuration in any
workspace used by that profile. This includes unattended runs using the same
configuration. Review edits that can influence future sessions. No other
profile, SSH policy, mount or container was changed.

## Verification

- A process using the installed Hermes tools as UID 10000 observed the old
  and new setting without a restart. Native writes and patches succeeded
  on disposable SOUL.md and AGENTS.md files in both Hermes home and the Ops
  checkout. Both real SOUL.md paths passed the guards and opened for writing
  without truncation. Their digests still match Git. The environment-file
  write denial and secret redaction remained enabled.
- The running coordinator's terminal tool verified the management health
  operation, host identities and root access. It wrote, read and removed
  temporary files in each root home and in each Hermes directory as its
  owner. OS protections and read-only mounts still apply.
- The live Nexus forced command supports `sudo`, which the older tracked
  `hosts/nexus/files/usr/local/libexec/hermes-nexus-mgmt` omits. Do not
  redeploy that older copy over the live dispatcher. No SSH changes were
  necessary for this request.
- The host checkout's fast-forward preflight stopped on an existing edit to
  `shared/hermes/qdrant-session-close/__init__.py`. Preserve it and the
  unrelated sshd edit. Reconcile the overlapping plugin work before advancing
  that checkout. The coordinator has a separate Ops checkout.
- The original Desktop turn was not replayed. This change permits edits.
  [Automatic publication of diagnostic findings](2026-12-19-nexus-desktop-memory-closeout.md)
  remains unverified.

## Rollback

Remove only `security.protected_instruction_files` from the default
profile to restore the previous default of true. Check the effective guard
again and revert the overlay in Git. The root-only preimage at
`/var/backups/homelab/hermes/config.yaml.before-instruction-writes` was
verified byte for byte. Preserve subsequent private configuration edits.
