# Photon owner command menu

The existing `photon-bridge` plugin is enabled in the main Hermes profile. On
Nexus, its container path is `/opt/data/plugins/photon-bridge`, mounted from
`/srv/containers/data/hermes/data/plugins/photon-bridge`. The installed
`__init__.py` is the bridge patch's preimage and has SHA-256
`da1f26a02578070531269ac88d90ff2457aca255c783574627b53d35585c00ff`.

Bare `/new` in the authorized owner home DM opens a two-minute, one-use
Confirm/Cancel poll. Known sidecar rejection before sending offers numbered
replies tied to that request. A timeout, unknown error, or success response
without a message ID does not offer a text confirmation. A subsequent request
replaces the previous one. The gateway refuses bare owner-home `/new` when
the bridge cannot handle the confirmation. The selected option, sender, exact route entry, and
stop epoch must match at confirmation. The same route lock used by auto-follow
serializes the confirmed reset, including stop and cleanup, with a route switch.
An auto-follow during poll delivery can leave a visible stale poll. Its vote is
rejected. The reset also compares the expected route entry under the store lock
before replacing it.

Hermes handles `/new <name>`, `/reset`, `/compact`, and `/help <query>`
through its native paths and approval settings. Bare owner `/help` describes
the Photon shortcuts. Nearby typos get a suggestion only when the command
does not resolve as a built-in, retired, quick, plugin, skill, or bundle
command. Native dispatch remains available on other routes.

The owner-only `/session` picker also lists eligible canonical CLI, TUI, and
Desktop history whose recorded principal matches the host owner. The bridge
still requires explicit cross-origin slash-admin access and passes selections
to native `/resume --all`.

The existing Photon response transform recognizes linked local sessions with
full `local-` IDs containing exactly 64 lowercase hex digits, owner route
match, default profile, and saved CLI, TUI, or Desktop creation provenance.
The transform excludes hidden, archived, delegated, worker, and background
rows. It decorates the existing routed reply, including a viewer turn already
delivered through that route. The separate CLI/TUI standalone mirror keeps its
previous eligibility.

## Integration and rollback

1. On the selected Hermes v1.0.0 image, run
   `git apply --check photon-command-menu.patch` from the Hermes source root
   after the existing v1.0.0 compatibility patch. Apply this patch with
   `git apply photon-command-menu.patch`. It uses standard `a/` and `b/` paths.
   The patch belongs in the image build so recreation preserves it. It does
   not change the Photon sidecar.
2. Record the running image and retain the original plugin package in the
   approved rollback location. In a staging copy of the existing plugin
   directory, verify the `__init__.py` SHA-256 above and run
   `git apply --check bridge.patch` followed by `git apply bridge.patch`.
   Copy `command_menu.py` next to the patched `__init__.py`. Keep the existing
   manifest, owner config, and file ownership. Stage the bridge and image for
   the same parent-coordinated cutover. Restore both saved preimages for
   rollback.
3. For the offline check, copy the installed preimages into a private staging
   directory with `bridge/__init__.py` and `hermes/` containing the paths
   shown in the compatibility patch plus `hermes_cli/commands.py` and
   `gateway/session_authority.py`. Apply the patches to those copies and run
   `timeout 20s python3 -B check.py <stage>` from this directory. The check
   uses simulated transport and storage with extracted native code. Live
   iMessage poll interaction and reply rendering require separate acceptance.
