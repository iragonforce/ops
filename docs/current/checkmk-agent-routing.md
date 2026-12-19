# Checkmk agent routing

- Verified: The Nexus Checkmk site `cmk` uses the existing strict-SSH data-source programs to reach the Nexus relay. A cache-bypassing `cmk --no-cache -d HOST` returned the expected agent headers for `nexus` (`nexus`), `tensor` (`tensor`), `qubit` (`qubit`), and `udr7` (`Dream-Router-7`) on December 19, 2026.
- Verified: The existing site key is restricted to the Checkmk container's `proxy-backend` source and the fixed command `/usr/local/libexec/checkmk/relay.py --from-ssh`. The relay accepts exactly the four configured host names, uses pinned SSH host keys for peers, and rejects an unexpected agent header before returning data. Unit-level identity probes and a non-collector request through the live site SSH key verified rejection.
- Verified: Nexus routes to the unchanged UDR7 collector over LAN and to Tensor and Qubit over Tailscale. Tensor and Qubit use the existing Nexus collector key, restricted to the Nexus Tailscale source and their exact `run-host.sh` commands. Direct relay checks and Checkmk site checks both returned the correct remote host names. No key material belongs in Git.

If several hosts report the same unexpected services or failures, compare headers before rediscovering services or diagnosing the monitored hosts. The exact documented host names are intentional; update the relay and verify live collection if a host is renamed.
