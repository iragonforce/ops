# Qubit Obsidian automation

## Legacy Anki watcher

- Verified: Qubit's `obsidian-anki-flashcards` LaunchAgent was retired on December 14, 2026. `launchctl print-disabled` showed the label disabled, `launchctl print` could not find it in the user's GUI domain, and no matching watcher process was running.
- Verified: The retired plist was removed from the active LaunchAgents directory and read back from its private recovery location with the same Git blob ID as the repository-owned plist. The legacy script and application state were not changed. `inventory/deployments.json` no longer lists the plist as an installation target.

See [retirement and rollback](../changes/2026-12-14-qubit-anki-watcher-retirement.md).
