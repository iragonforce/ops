# Nexus Minecraft Bedrock

- Verified: The `minecraft-bedrock` service uses a four-CPU quota, a 4 GiB RAM cap and 512 MiB additional swap allowance. The [managed Compose definition](../../hosts/nexus/files/srv/containers/compose/minecraft-bedrock/compose.yaml) matches live Docker cgroup limits.
- Verified: The Serega Craft server console lists one preloaded ticking area, `spawn_128`, only in the Overworld. Its X and Z bounds are both `-64` through `63`; Nether and End are not included. Cheats remain off.

See the [December 14, 2026 change record](../changes/2026-12-14-minecraft-spawn-ticking-area.md) for readback, verification limits, and rollback commands.
