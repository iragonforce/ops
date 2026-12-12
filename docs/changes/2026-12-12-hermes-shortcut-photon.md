# Hermes Shortcut and Photon conversation routing

## Objective

Start a fresh owner conversation from SSH standard input, keep it interactive in tmux,
and route the owner’s Photon DM to the same conversation. Add Photon command discovery,
typo suggestions and `/new` confirmation.

## Implementation and checks

- The coordinator uses the pinned Hermes v1.0.0 base. The attended create path uses the
  native session authority and existing owner DM identity. Route switches compare the
  original route entry, wait for active input to settle, and coalesce pending requests.
  The native route watcher publishes successful switches to active viewers.
- The launcher requires both an admitted local message and a verified Photon route. It uses
  an isolated tmux launch marker carrying the exact fresh session ID. The first local
  admission must match the startup message digest. Its tests exercise literal
  multiline input, concurrent allocation around occupied windows and partial failures.
- The command menu extends the existing Photon bridge. Native command authorization
  applies to the menu and the selected action. Poll replies are checked against owner,
  pending poll identity and the session route before a reset.

## Activation and rollback

The owner authorized production activation. Compose recreated only the Hermes coordinator
on December 12. The separate Photon service and Tensor worker kept their container IDs.
The previous live image is `localhost/hermes-agent:v1.0.0-tools-1-continuous-memory-rc1`
(`sha256:6908666826d9bd25d41516596985c1c01fe1fc5de0698c2a062d5c732d9be6e9`).
The previous Compose SHA-256 is
`6a9e01c530af519156e42338cf629d04219be0c47345d1137f84484227ff5f0d`.
The live Photon bridge preimage has SHA-256
`da1f26a02578070531269ac88d90ff2457aca255c783574627b53d35585c00ff`.
The Compose and plugin preimages were verified and saved in the root-only
`/var/backups/homelab/hermes/photon-shortcut/`. Restore those files, move the added Photon
menu module aside, and recreate only the coordinator on the previous image for rollback.
The launcher and man page can be removed independently after verifying their deployed digests.

Confirm bidirectional tmux and Photon messages in one session, Desktop routing,
and a phone poll vote after the cutover. Isolated checks cannot establish those outcomes.

The staged image is `localhost/hermes-agent:v1.0.0-tools-1-photon-shortcut`
(`sha256:483f28c7e31986c070aa2ee786f1b075ceb1b1771c8869015760f2da0276aca2`).
Six launcher tests, two follow tests, the offline Photon menu checks, candidate module imports,
TUI bundle syntax, and the first-admission receipt fixture passed. After recreation, Docker
reported a healthy coordinator with zero restarts. Hermes reported a running gateway and a
connected Photon adapter. The separate Photon service returned HTTP 200. The launcher and
man page matched their Git-managed files, and the launcher help ran as the intended SSH user.
Photon bridge discovery, import, and registration passed Plugin Doctor. A fresh quiet
CLI inference returned the exact expected response and exited zero.
The deployed application source is `a58fc82520ecc55bba8385369faeb532012f6c4f`.
