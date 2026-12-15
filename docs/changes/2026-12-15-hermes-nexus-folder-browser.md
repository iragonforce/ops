# Browse the Nexus filesystem from Hermes Desktop

The Desktop folder picker calls the dashboard's `/api/fs/list`. The
deployment's managed root is `/opt/data`, so a list request for `/` used
to return HTTP 403. The privileged Nexus SSH route is independent.

The derived Hermes v1.0.0 image treats the exact picker listing path
`/` as the managed browser root. The dashboard's read and write
boundaries remain in place. The Compose volume at `/opt/data/nexus`
exposes the host root filesystem as a read-only, nonrecursive bind
with nodev, nosuid and noexec options. Nested host mounts such as
`/proc` and `/run` are excluded. Shared datasets retain their existing
mounts. The derived image uses the already deployed v1.0.0 Photon
image as its parent, without upgrading Hermes.

The initial rollout set the global dashboard root to `/`. Verification
showed that this would admit the runtime credential and process
environment paths, so the service was stopped and the setting removed.
Keep the dashboard root scoped to `/opt/data`.

`iragonforce` can use `sudo -i` on Nexus. The coordinator can use
`ssh -T nexus-mgmt 'sudo ...'`. Both routes were verified at UID 0
from the host's `/`, including permission to list and traverse
`/root`. The dashboard continues to use its unprivileged OS identity.

The running folder-list handler returned entries for `/`,
`/opt/data/nexus`, `/opt/data/nexus/etc` and `/opt/data/workspace`.
Direct reads of `/`, the runtime credential, process environment and
Hermes SSH credential paths were denied. The live mount was read-only,
the host Docker socket and proc mount were absent, an unauthenticated
HTTP listing returned 401 and gateway health returned 200. The signed-in
Desktop UI itself was not exercised.

To roll back, restore the saved Compose preimage at
`/run/hermes-nexus-browser/compose.before` while it is available, or
remove the host-root volume and point the service back to
`localhost/hermes-agent:v1.0.0-tools-1-photon-shortcut`. Recreate the
`hermes` service and verify gateway health.
