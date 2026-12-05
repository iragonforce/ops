# Nexus Hermes retrieval selection

The default coordinator SOUL now calls for one topic-only, current-mode Qdrant search with a limit of three before broad discovery on nontrivial investigations of known infrastructure, configured services, or prior work. It requires source references and independent verification of consequential findings. It allows one targeted, origin-filtered historical search when needed and directs the coordinator to continue with deterministic tools on an unavailable or queued search or an expired deadline. Simple, new, and history-insensitive tasks skip retrieval.

The guarded installer deployed only `/srv/containers/data/hermes/data/SOUL.md` (`/opt/data/SOUL.md` in Hermes). The running gateway loaded the revised policy in both fresh default-profile TUI prompts. The existing discovery tools, queued embedding route and delegation policy stayed in place. The queued search uses the existing embedding wait. This acceptance did not induce an outage or queue timeout.

## Live acceptance

Both tests used fresh ordinary Nexus TUI sessions with the default `openai-codex/gpt-6-sol` route on December 4 at 19:07 EST.

- Proton Bridge, session `local-ea9e86710c5bd30dd96834657d8793f056a701494fbe483ea35d505571f0567c`. One current-mode search with limit three ran after targeted orientation reads and before the first broad repository discovery. The search took 15.82 seconds and returned the Bridge baseline in [finance.md](../current/finance.md#email-receipts-and-price-history-starting-point) as point `f5b62927-6d2e-55c6-a572-f76effab8987`, validated at Git revision `2d453f3`. The one origin-filtered historical search took 15.90 seconds and missed the forwarding passage. A later Git search found the [November 9 mail discovery record](2026-11-09-finance-import-pilot-and-mail-discovery.md). A read-only `systemctl show` on Nexus confirmed the Bridge was active and running. The trace showed no mail or service changes and no analyst dispatch.
- Trivial arithmetic, session `local-0be7a8294e7a45af91f5969cc91a96b2d7f60fa1b6c7089c98e8dc796a7ff204`. The correct answer took one model call with zero tools.

The Bridge turn took 13 model calls and 31 tool calls. Tool discovery and the two distinct lookups used four calls and about 6.4k characters of tool results. The two searches took 31.72 seconds in total. Retrieval surfaced the Bridge baseline before broad discovery. The session still ran broad Git or file discovery and four session-history calls, so the duplicate-search criterion passed for Qdrant only. This narrower task differs from the original authenticated IMAP investigation. The run did not establish a reduction in discovery calls, elapsed time, tokens, or allowance.

## Rollback

Restore only the SOUL source from `d69156d` in a clean Ops worktree. With the inventory still recording the deployed digest from this change, preview and apply the exact SOUL target through the guarded installer. Verify digest `23dbef98dcdbbbf0d122718172db2201b50a37f9394131e1209b09306ed3dcd7`, ownership and mode, then record the restored digest in the inventory. Verify a fresh coordinator prompt. The deployment requires no gateway restart.
