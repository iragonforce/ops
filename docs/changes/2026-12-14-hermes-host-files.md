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

## Production recovery

After Nexus rebooted on December 14, `agent-secrets.service` failed to
unseal `bws-access-token`. Docker could not start Hermes because the service
had not recreated `/run/agent-credentials/hermes.env`.

The owner staged the Bitwarden machine-account token in root-only volatile
storage. Bitwarden authenticated it and returned all 24 required bindings.
Nexus resealed it using the original TPM-only SHA-256 PCR 7 policy. A
decryption readback matched before the sealed credential was installed.
The encrypted preimage remains at
`/etc/credstore.encrypted/bws-access-token.pre-reseal` for targeted rollback
if the previous TPM state is restored. The temporary plaintext staging file
was removed after acceptance.

The credential service succeeded and the existing Hermes container reached
Docker healthy status with gateway HTTP 200. The running coordinator's
terminal tool reached Qubit and Tensor and checked the vault file's remote
read and write permissions and clean Git status. The same tool reached the
Nexus health command and verified the root dispatcher. These checks used
the running service after restart. A second Nexus reboot and Qubit's
Tailscale fallback were not exercised.

## Rollback

The live SSH config change consists of a leading
`Include /opt/data/.ssh/homelab-hosts.conf` line and a blank line. To roll
back, remove those lines and the managed fragment. Restore the instruction
copies by removing only the appended “Remote files from Nexus Hermes”
section and preceding blank line. The preimage SHA-256 for the original
SSH config is
`ef4dd2ae74f63988c1288a1438304501e81c4fd83b751cf447dde968227ba52b`.
Use Git to revert the source changes based on `842ea96`.
