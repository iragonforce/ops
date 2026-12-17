# Nexus Bedrock — CraftControl telemetry deployment

2026-12-17: the owner approved the Vanilla+ roadmap, accepting potential loss of achievements but retaining Hard survival, online authentication and disabled cheats. No X-ray, Keep Inventory or progression bypasses are authorized.

## Verified

- The isolated runtime test restored a coordinated backup and loaded CraftControl Telemetry 0.6.0 on Bedrock 1.26.70.3. Startup and requested snapshots passed, with no production interruption.
- The live deployment guard accepted the scoped Compose change. Bedrock reported zero players before shutdown.
- The previous live backup attempt failed at save-hold readiness. The deployment instead stopped Bedrock cleanly and created and verified a fresh coordinated offline backup, ID `20261217T195717.848551Z`.
- The guarded deployment applied `CONTENT_LOG_CONSOLE_OUTPUT_ENABLED: "true"` and reported the deployed SHA-256 `a6b10d2dd2631e6cfa52949e0b3dde46edd06d1e5a4c558f3bf6a073f0e8c5c1`. The manifest records that receipt.
- Production startup and an explicitly requested telemetry snapshot succeeded. CraftControl recognizes the installed and enabled pack. Hard survival, disabled cheats and online authentication were verified.
- The deployment did not grant CraftControl write access to Minecraft data or change the LAN relay.

Evidence: owner-provided Nexus output from [deployment revision be2fec2](https://github.com/iragonforce/minecraft-server/commit/be2fec27964a10455d1adf2a5699e3cb21487b42). Regression run: https://github.com/iragonforce/minecraft-server/actions/runs/50137640039

## Outstanding checks

Real player activity ingestion into CraftControl, an actual Xbox join after deployment, and the next scheduled online backup are unverified. The prior online save-hold failure is not established as fixed. Achievement compatibility is not an acceptance gate.

## Recovery

Local protected preimages are in `/var/backups/homelab/minecraft-bedrock/telemetry-4z769x84`. The coordinated recovery set above includes the stopped world, manager database and configuration.

For targeted rollback, stop Bedrock cleanly, revert the single Compose logging override and restore the original pack association state from the protected preimages. Move the newly added telemetry pack into protected recovery storage, preserving all other packs. Recreate only the Bedrock service and verify health and actual client connectivity. Do not overwrite newer gameplay with an older world backup. Telemetry dynamic properties may remain in the world. Reconcile the deployment digest with observed rollback state.
