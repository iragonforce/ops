# Hermes fresh-context recovery rehearsal

On December 3, the Nexus Hermes v0.23.6 coordinator CLI recovered an
interrupted synthetic task using only the card ID, a native Kanban board and
the fixture's Git checkout. The installed image was
`localhost/hermes-agent:v0.23.6-tools-1-native-delegation` at
`sha256:9810bc688b9c2108c17c0dc4fcbcf40fa9781cda266071028b49df37fec3a4dc`,
with Ops at `5adaf874b8ba4d39db1c5e60e766b88a3ac119de`. The disposable
container ran as UID 10000 with `--network none`. It had no production mounts
or credentials.

1. The first `hermes chat --cli --oneshot` read the fixture's Git revision and
   posted it with `kanban_comment`. After the tool confirmed that the comment
   committed, the test killed the CLI process group and confirmed exit by
   SIGKILL. An operator step marked the unfinished card blocked. The fixture
   advanced the checkout to a decoy commit before recovery.
2. The replacement CLI started in a separate Hermes profile directory with
   only fixture configuration and a fresh session store. Its prompt supplied
   the card ID. A loopback responder asserted that its first request lacked
   the revision, card constraint and expected file contents. Every
   replacement request lacked a marker from the prior chat.
3. The replacement used `kanban_show` to recover the checkpoint and
   constraint, `git show` to verify the pinned object's file, and
   `kanban_complete` to record the verified facts. Separate readback found
   exactly one blocked run, one completed run and one checkpoint comment.
   Board integrity passed. The two session IDs were distinct and had no
   parent. The Git checkout stayed clean on its decoy HEAD.

The original and replacement CLIs made three and four requests to their
respective loopback fixtures. The replacement's session counters recorded
three tool calls and the responder's synthetic usage of 200 input and 48
output tokens. Those counters carry no allowance evidence. The scripted
responses exercise manual recovery through the real CLI and native tools.
Assessment of a hosted model's recovery decisions, automatic worker reclaim
and the owner's Minecraft task remain open.

For isolated CLI rehearsals, put both test profiles under the same disposable
`.hermes/profiles` root so the board is shared and each profile gets its own
session database. Standalone test homes resolved to separate board files in
the first probe. The successful probe also closed the predecessor's loopback
listener before starting the replacement. The container and its generated
state were discarded. This rehearsal requires no production rollback.
