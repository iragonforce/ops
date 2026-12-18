# Nexus Minecraft Bedrock

- Verified: The `minecraft-bedrock` service uses a four-CPU quota, a 4 GiB RAM cap and 512 MiB additional swap allowance. The [managed Compose definition](../../hosts/nexus/files/srv/containers/compose/minecraft-bedrock/compose.yaml) matches live Docker cgroup limits.
- Verified: Nexus Serega Craft requires its paired durability HUD resource pack on join. The [managed Compose definition](../../hosts/nexus/files/srv/containers/compose/minecraft-bedrock/compose.yaml) sets `TEXTUREPACK_REQUIRED=true`; Docker inspect and the generated `server.properties` confirmed the setting. Xbox client download and layout are separate acceptance checks.
- Verified: The Serega Craft server console lists one preloaded ticking area, `spawn_128`, only in the Overworld. Its X and Z bounds are both `-64` through `63`; Nether and End are not included. Cheats remain off.

See the [December 14, 2026 change record](../changes/2026-12-14-minecraft-spawn-ticking-area.md) for readback, verification limits, and rollback commands.

- Verified (December 17, 2026): CraftControl Telemetry 0.6.0 is enabled in Serega Craft on Bedrock 1.26.70.3. Console content logging is enabled through Compose. A fresh offline coordinated backup, startup and a requested telemetry snapshot passed. Hard survival, online authentication and disabled cheats remain in effect. Actual player statistics ingestion, Xbox joining and the next scheduled live backup remain unverified. See the [telemetry change record](../changes/2026-12-17-minecraft-telemetry.md).
