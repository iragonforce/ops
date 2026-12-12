# Hermes Shortcut on Nexus

These instructions apply after the coordinator image and the launcher have been activated.

Use **Ask for Input** with the Text type, then pass the result as the input to
**Run Script over SSH**. For an SSH action that connects as root, use:

```sh
runuser -u iragonforce -- /usr/local/bin/hermes-shortcut
```

The command reads the message from standard input. It returns a JSON receipt containing the
tmux window and pane, Hermes session ID, message admission and Photon routing status, and
notification status. Exit 3 means the window may have started and the result is pending.
If a window and pane were returned, inspect that pane before retrying. Hermes may already
have accepted the message.

The launcher needs Python 3, tmux, access to the existing Docker service, and the
`nexus` tmux session. It starts Hermes in the first unused window from index 3 and
uses the default profile and standard workspace. Open the reported pane to continue
the same conversation from Nexus, or reply to Hermes in the configured Photon iMessage DM.

An attended conversation started on the default gateway by the owner from CLI, TUI or the
Desktop app can move the Photon DM to that conversation. The move waits for active turns to settle.
A manual route change supersedes a pending automatic move. While the move is pending, local
turns can start in the pane and only turns on the linked route are mirrored to iMessage.
Use `/session` to switch back through the existing session picker. `/new` opens a short confirmation menu.
`/new <name>` uses Hermes's native named-session command. `/compact` and `/compact --preview`
use the native compression command. `/help` lists the owner DM shortcuts.

The coordinator image enables the routing policy with `HERMES_PHOTON_FOLLOW=1`.
The image is built at Hermes v1.0.0 using the existing pinned base and compatibility patch.
The Photon menu also uses the existing `photon-bridge` plugin. Its independently tracked patch
and companion module live under `shared/hermes/photon-command-menu/`.
