# Nexus Hermes Gemini analyst route

The December 3 rehearsal used the existing Antigravity login in the Hermes v0.23.6 coordinator container at UID 10000. `agy` v1.5.14 returned `SUCCESS` for `/quota`, with 94% of the shared Gemini weekly allowance remaining and reset at 04:37:33 UTC on December 9. Its authenticated `models` command returned only `gemini-4-hydrogen-high`, `gemini-4-hydrogen-xhigh`, `gemini-4-hydrogen-medium`, and `gemini-4-hydrogen-low`.

Google retired Gemini 3.8 Flash on November 30 and lists Gemini 3.1 Pro for Gemini Enterprise. Neither model was available to the existing login. The earlier `antigravity-agy` probes for `gemini-3.8-flash-low` and `gemini-3.1-pro-low` ended in `AgyError` when Antigravity returned a non-success result. They preserved no more specific upstream status. The earlier Flash auditor run through DirectSDK recorded HTTP 429. The authenticated model catalog and weekly quota describe distinct checks. [Google Antigravity model availability](https://antigravity.google/docs/models)

The already scheduled Flash auditor's next recorded run at 21:34 EST on
December 3 failed with `RuntimeError`. The adapter resolved the retired
alias to `gemini-3.8-flash-medium` and rejected passing it with
`--effort "medium"`. This was an invalid model selection. The cron
definition and credentials were preserved. No manual rerun was made.

A single direct completion through the installed `antigravity-agy` adapter with `gemini-4-hydrogen-high`, an empty tool list, and `tool_choice=none` returned the exact synthetic marker in 5.1 seconds. It finished with `stop` and no tool calls. The existing DirectSDK chat selector had independently used the same model on December 2. [Qdrant selector evidence](../current/hermes-qdrant-memory.md)

## Native delegation result

The native `profile_routes` fixture used a temporary Hermes home, a loopback coordinator, explicit profile `gemini-hydrogen`, and a fixed synthetic excerpt marked `[E1]`. Model provider discovery is scoped to the active Hermes profile. A profile-local `plugins/antigravity-agy` symlink to the existing adapter resolved the exact Hydrogen route. The rehearsal used the existing container login at `/opt/data` and copied no credentials.

The fixture admitted one AGY process only after the child submitted zero tool schemas and the empty fallback chain was verified. The relay excluded default components, disabled inheritance of MCP servers, and declared no MCP server. The matching protected AGY conversation recorded the synthetic excerpt, followed by eight HTTP 429 `RESOURCE_EXHAUSTED` errors during Antigravity's native recovery. The provider record did not name the exhausted bucket. The loopback harness hit its 120-second deadline. The conversation records no assistant result or tool event, so native Gemini acceptance remains open even though the preceding direct adapter probe passed.

Keep Gemini outside the production profile allowlist until one bounded native turn returns the cited result through the same profile and adapter. The rehearsal changed no live profile, credentials, or coordinator configuration and requires no production rollback.
