# Obsidian vault Git synchronization

## Live transport

- Verified: On December 14, 2026 the `secondbrain-active` Syncthing folder was paused on Qubit, Nexus and Tensor. Syncthing API readback confirmed that the other folder configurations were unchanged.
- Verified: Qubit opens its independent, local `~/secondBrain` vault; the Obsidian CLI returned the new root and Obsidian Git commands. The installed plugin is configured for two-minute synchronization while Obsidian is running, with pull-before-push and no preferred conflict side.
- Verified: Nexus and Tensor receive the vault through `obsidian-vault-pull.timer` at two-minute intervals after each run. The deployed service invokes fast-forward-only Git, refuses a dirty worktree and never commits or pushes automatically. `systemctl list-timers` on Nexus and `systemctl --user list-timers` on Tensor showed the timers active.
- Verified: Nexus Obsidian's existing `/vault` mount resolves to the new host checkout at `/home/iragonforce/secondBrain` (matching device and inode); its GUI HTTP endpoint returned its pre-cutover authentication status. Git and LFS run on the host, not inside the container.
- Verified: The True Recall `.true-recall/` tree is ignored in current vault Git. Local database and backup files were preserved; review history is not synchronized through Git.

## Using the Linux checkouts

For Nexus use the host shell (not the Obsidian container). Stage only the intended paths, review `git diff --cached`, commit, and use a normal `git push origin secondBrain`. For Tensor, the Obsidian Git plugin's automatic routines stay off so it does not compete with the host timer; manual commits and pushes are fine. A dirty or divergent checkout must be reconciled before the next automatic fast-forward; do not reset it merely to clear the status. Use `journalctl -u obsidian-vault-pull.service` on Nexus or `journalctl --user -u obsidian-vault-pull.service` on Tensor to inspect failures.

See the [cutover and rollback record](../changes/2026-12-14-obsidian-git-cutover.md).
