# Serega Craft required durability HUD resource

On December 17, 2026 (Toronto), the owner requested deployment of the compact durability HUD to Serega Craft. The Minecraft repository owns the paired behavior and resource packs and the [guarded installer](https://github.com/iragonforce/minecraft-server/commit/38e1dfb461df9f145249a66ee9f7aeb2f88d81d1). Ops owns the Compose environment setting requiring the matching HUD on join, so its display data is not rendered without the client layout.

- Verified: The rendered Compose diff was limited to `TEXTUREPACK_REQUIRED=false` → `true`. Nexus had zero connected players, and the installer verified a fresh offline coordinated backup before recreating only Bedrock. The image, bind mount, LAN IP, and survival/authentication settings were unchanged.
- Verified: Nexus Docker inspect and generated `server.properties` showed the required pack setting after recreation. The two 0.2.0 pack associations were present, server health and the LAN relay were active, and CraftControl returned a fresh snapshot. The live Compose SHA-256 matched the deployment inventory.

Xbox resource download, HUD layout, and in-game behavior were not server-verifiable. For rollback, use the guarded zero-player stop and the saved original Compose, server properties, behavior pack and association; remove only the newly added HUD pack and its new association, and recreate Bedrock with the original Compose. Do not restore world data for a pack rollback.
