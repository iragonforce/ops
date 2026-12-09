# Serega Craft native Bedrock LAN relay

At 01:12 EST on December 9, 2026, Nexus switched the Xbox LAN listener to the native Bedrock relay. The `1.26.70` client sent a valid LAN signaling packet type that the old NetherNetProxy ignored. The temporary relay had already allowed the Xbox to spawn in the world, and a fresh join failed again after the old proxy resumed. [Trial record](https://github.com/iragonforce/minecraft-server/blob/05f1c40/CHANGELOG.md)

The existing enabled `nethernet-proxy.service` now uses an Ops-managed systemd drop-in to run `/usr/local/libexec/bedrock-lan-relay`. The relay forwards UDP 7551 from the console LAN to Bedrock's native responder, with separate backend sockets per client. The service retains its existing unprivileged account and sandbox. Bedrock handles authentication and the allowlist. Gameplay goes directly between the clients and Bedrock.

Executable and manual source are in [minecraft-server revision `ad16671`](https://github.com/iragonforce/minecraft-server/commit/ad16671bb65bbcc252f021feb42e51056fa7eb37). Their deployed SHA-256 digests are `730735ee7f3ad07791cc9a8c84a05e5e6ae9ae39630457494a9a49499fb9c462` and `fadc8359782bb6106c2d5d69755894cbbc2c66de370328be7b113df5a3d12e25`. Ops owns the drop-in and its digest in `inventory/deployments.json`.

The UDP test passed for two clients, stable peer routing, and rejection of an out-of-subnet sender. The native discovery response passed on a test port under the service account. After the switch, systemd verification and guarded installer readback passed. Tensor received the native `1.26.70` LAN card with protocol `2259` and online authentication enabled. Bedrock stayed healthy with the same container ID, start time and restart count. No host reboot was performed.

The owner relaunched Minecraft on Xbox, selected Serega Craft from the LAN list and confirmed the world loaded. Bedrock logged a fresh spawn at 01:14 EST and one player was online at the follow-up check.

To restore the former listener, move only `/etc/systemd/system/nethernet-proxy.service.d/bedrock-lan-relay.conf` out of the systemd drop-in directory after checking its manifest digest. Run `systemctl daemon-reload` and restart `nethernet-proxy.service`. The original proxy binary, unit and config remain installed. Verify UDP 7551 and leave the Bedrock service running. The former proxy is expected to reproduce the `1.26.70` LAN join failure.
