# Shared Hermes access to host files

The coordinator's Linux container rejected a patch aimed at Qubit's
`/Users/iragonforce/secondBrain/.gitignore`. That path exists on Qubit.
The local file tools run in the container and retain their `/opt/data`
write boundary. The separately configured Qubit SSH alias also failed
because its TCP proxy used `nc`, which the deployed image lacks.

The coordinator now includes the managed `homelab-hosts.conf` from its
existing SSH config. It uses the repository's Python TCP helper for the
Qubit LAN and Tailscale endpoints and names the existing pinned Nexus
dispatcher `nexus-mgmt`. Tensor uses its existing route. The instructions
in `AGENTS.md` and the two live coordinator instruction copies direct
host file operations through the remote shell and require remote readback.
The live copies had local differences, so deployment appended the new
section without replacing their existing contents.

## Acceptance

A disposable instance of the deployed image used the production Docker VLAN
address and MAC while the main container was stopped. It used UID 10000,
the installed SSH config and pinned coordinator identities. The original
Qubit alias failed and the candidate succeeded on the wired LAN. The installed
aliases reached Qubit and Tensor as `iragonforce`; each could create, read
and remove a temporary file in the home directory. Both hosts returned a clean
Git status for the vault's `.gitignore`, which was readable and writable.
The Nexus management health command and existing root dispatcher responded.
Effective SSH options for Tensor, GitHub and the two unrelated aliases matched
the pre-change options. Qubit's Tailscale fallback was not exercised.

Production gateway acceptance is blocked. After Nexus rebooted on December
14, `agent-secrets.service` failed to unseal `bws-access-token` with the TPM
and did not recreate `/run/agent-credentials/hermes.env`. Docker cannot start
Hermes with that bind source missing. Restore the existing sealed credential
through the approved Bitwarden recovery path, then check gateway health and
exercise the same routes in a fresh coordinator session.

## Rollback

The live SSH config change consists of a leading
`Include /opt/data/.ssh/homelab-hosts.conf` line and a blank line. To roll
back, remove those lines and the managed fragment. Restore the instruction
copies by removing only the appended “Remote files from Nexus Hermes”
section and preceding blank line. The preimage SHA-256 for the original
SSH config is
`ef4dd2ae74f63988c1288a1438304501e81c4fd83b751cf447dde968227ba52b`.
Use Git to revert the source changes based on `842ea96`.
