# GitHub project memory discovery and retrieval

The existing Nexus Qdrant service now tracks registered public GitHub
projects by branch. The writer fetched these `main` refs through anonymous
HTTPS into its private bare mirrors.

| Repository | Verified branch head |
| --- | --- |
| `iragonforce/craftcontrol` | `8624272e7cd05bf73e809ecf217cad80a1ddc5ec` |
| `iragonforce/dotfiles` | `3cc1fea30648d529279ee448cb81f846ad3dbd94` |
| `iragonforce/keycue` | `231c209c79b43e26c2f853d50532872d607a42d1` |

Ops remains on `consolidate` with its existing writer and checkpoints.
The default Hermes profile now checks its own project's repository and
branch, uses authoring and secret checks before public publication, and
publishes finished reports in the project's existing repository. The
registry contains CraftControl and dotfiles because they own independent
engineering source. Their baseline discovery found no eligible report or
current paths. Host configuration mirrors continue to use Ops as their
authoritative infrastructure source.

KeyCue first mirrored `9e21e93` with zero eligible sources. A targeted
regression added coverage for the hardware-free JSON fallback and verified
that Ghostty remained the requested app, the global layer supplied the V/T/F
frame, and the offline preview did not call HID discovery or writes. All
30 offline tests and the outgoing secret scan passed. The commit published
the regression, a current note and a dated report to `main`.

After publication the installed atomic writer command discovered the two
new paths from the remote branch and selected one exact `- Verified:`
bullet from each. It queued both through the existing Nexus outbox. Later
successful invocations of `qdrant-memory.service` acknowledged two Qdrant
upserts, read both IDs back, and found both via focused Tensor embeddings.
The ordinary Hermes session returned `requested_scope=app:ghostty` and
`matched_scope=global` with point `e9d857b6-e3a2-576b-8943-d45445798469`
and its pinned Git source in 16.40 seconds. The dated report is point
`dd9b026b-871c-5fe3-a117-c4773dedc76b` and is retained as historical evidence.
An independent Qdrant readback confirmed the source provenance and all 4,096
dimensions for both points. Reconciliation verified both again without
another upsert. A separate orientation chat identified `iragonforce/keycue`
and `main` without being given the repository or branch name.

- [Current KeyCue evidence](https://github.com/iragonforce/keycue/blob/231c209c79b43e26c2f853d50532872d607a42d1/docs/current/preview-json.md#L3)
- [Dated KeyCue report](https://github.com/iragonforce/keycue/blob/231c209c79b43e26c2f853d50532872d607a42d1/docs/changes/2026-12-07-preview-json-fallback.md#L3)

The initial deployed implementation is `fb16723`. Seven atomic regression tests and
the Qdrant suite of 51 tests passed, with three environment-dependent tests
skipped. The follow-up covers fenced and commented evidence, Markdown hard
breaks, branch rewrites, and facts competing for the same semantic ranking.
After a public branch rewrite the mirror preserves the old accepted tip
for historical work and discovers changes from the new tip. Current search
checks repository and branch authority and revalidates the excerpt against
the last successfully mirrored public commit. Historical results retain
their original revision.
Four model-only requests stayed queued during the run, with zero Gemini
calls in the project writer. Repository creation was not needed for the
acceptance project.

For rollback, restore the previous managed atomic drop-in and Hermes policy
with their verified digests, then reconcile the Qdrant MCP connection to
load the previous code. Leave the Git mirrors, queued requests, and existing
Qdrant points intact. The current-writer unit flag `--defer-gemini` can be
removed when Hydrogen quota returns so pending source selections resume.
