# 2026-12-14: Move the three-host Obsidian vault to Git

## Shipped

GitHub is the vault transport. Only the vault's `secondbrain-active` Syncthing folder was paused on Qubit, Nexus and Tensor. The other shares were left intact. Qubit moved its Obsidian registration to a local clone outside iCloud. The Linux checkouts replaced the old worktrees at their established paths without resetting or deleting them; Nexus retained its existing container bind and GUI configuration. True Recall's database and backups stay local and are excluded from Git. No drawing recovery or note processing ran.

Nexus and Tensor now run a guarded two-minute, fast-forward-only systemd pull. Qubit uses the Obsidian Git plugin's two-minute commit and pull settings while the app is running. Linux publishing remains an explicit normal Git push. The shared units and the Nexus dedicated user drop-in are in `81cd7ffd74919dc4e6859139e40134b031e7f7a2`; the five exact installation targets and read-back hashes are in `inventory/deployments.json`.

## Acceptance

- Syncthing API readback confirmed that the exact share was paused on each host and that other share configurations remained unchanged.
- The isolated clones were clean with 253 hydrated Git LFS payloads each and locally verified SHA-256 hashes. The Linux candidates passed `git lfs fsck` after the local review-state metadata change.
- Each host published one synthetic Markdown fixture and both peers received it. Qubit used actual Obsidian Git commit, push and pull commands and automatically received the Nexus fixture; Nexus and Tensor received updates through the installed systemd service and timer. A separate cleanup commit removed only those three fixtures.
- The isolated test showed a divergent fast-forward refusal with both edits intact. On Nexus the live service refused a dirty checkout with `ExecCondition=1`, then resumed after clean publication. `systemd-analyze verify`, guarded deployment readback, and enabled/active timer checks passed. Nexus restarted its existing Obsidian container; the live `/vault` inode matched the new checkout and the GUI endpoint returned the same authentication status as before.

The physical sleep/wake scenario and a new LFS upload were not separately induced; Nexus's pre-existing local Obsidian REST endpoint did not respond before the cutover and was not repaired here. Legacy vaults are retained for selective recovery, not automatically merged.

## Rollback

Stop the replacement sync transport first: `systemctl disable --now obsidian-vault-pull.timer` on Nexus and `systemctl --user disable --now obsidian-vault-pull.timer` on Tensor. On Qubit quit Obsidian, preserve any newer edits, and restore the private vault-registry preimage if necessary. On Linux stop writers, move the new checkout aside without deleting it, and move the corresponding pre-Git worktree back to the established path; on Nexus stop and restart only the existing Obsidian container to rebind the restored inode. Recheck the contents and reader health. Do not unpause Syncthing without explicit authorization and reconciliation: the old worktrees can differ from the new ones, and two active file transports can overwrite data. Do not restore the old Anki watcher as part of a Git rollback.
