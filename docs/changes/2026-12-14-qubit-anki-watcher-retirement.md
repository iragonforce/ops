# 2026-12-14: Retire Qubit's legacy Obsidian Anki watcher

Qubit no longer schedules `obsidian-anki-flashcards`. The migration to a single vault-processing workflow must not run in parallel with this writer. This change does not enable its replacement and does not change Anki or its decks.

- Disabled the exact per-user LaunchAgent label and relocated the matching plist out of `~/Library/LaunchAgents/` into the owner-only `~/.local/state/obsidian-ai-automation/retired-launchagents/` directory. The script, recovery source, and application state remain intact.
- Removed the live plist from `inventory/deployments.json` and `inventory/current.json`, while keeping the historic plist and script available as Git sources.
- Verified the disabled label, absent registration and process, absent installed path, and `plutil -lint` plus identical Git blob ID for the recovered plist (`5c1b88d9097a3da58d73c59ef409462fa3adf584`). No vault cutover or drawing restoration was performed in this milestone.

**Rollback:** Only with owner approval and after stopping any replacement writer, reintroduce the deployment target by reverting this change. On Qubit, verify that the local recovery plist has the blob ID above and that the original path is unused. Move the recovered plist back to `~/Library/LaunchAgents/`, run `launchctl enable "gui/$(id -u)/obsidian-anki-flashcards"`, bootstrap the plist into the same GUI domain, and verify it with `launchctl print`. Restoring the timer can immediately run the legacy writer.
