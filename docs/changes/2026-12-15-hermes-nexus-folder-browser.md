# Browse the Nexus filesystem from Hermes Desktop

The Desktop folder picker calls the Hermes dashboard's `/api/fs/list`,
which previously rejected `/` because the deployment defaulted to a
managed root of `/opt/data`. The Hermes terminal's privileged Nexus SSH
route operates independently of the dashboard.

The dashboard now admits the container's `/`. The Compose volume at
`/nexus` exposes the host root filesystem as read-only using a nonrecursive
bind, with nodev, nosuid and noexec mount options. Nested host mounts such
as `/proc` and `/run` are excluded. Dashboard authentication, file
credential guards and the agent's `/opt/data` write guard remain active.
The Compose source records the live v1.0.0 image and Photon setting that
were already in use before this change.

The owner and coordinator retain privilege through their existing routes.
`iragonforce` can use `sudo -i` on Nexus, and the coordinator can use
`ssh -T nexus-mgmt 'sudo ...'`. Both routes were verified at UID 0 from
the host's `/`, including permission to list and traverse `/root`.
The unprivileged dashboard still uses its own operating-system identity.

The running dashboard handler returned entries for `/`, `/nexus`,
`/nexus/etc` and `/opt/data/workspace`. The live mount was read-only,
the host Docker socket and proc mount were absent, reads of the
Hermes SSH credential directory were forbidden, and HTTP denied an
unauthenticated listing. The Hermes gateway returned HTTP 200.
The signed-in Desktop picker itself was not exercised.

For rollback restore the pre-deployment Compose file at
`/run/hermes-nexus-browser/compose.before` while it is available, or revert
the browser-root environment variable, mount and volume declaration.
Keep the already deployed image and Photon setting. Recreate only the
`hermes` service and check that the gateway is healthy.
