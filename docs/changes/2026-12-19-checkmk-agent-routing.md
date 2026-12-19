# Restore Checkmk agent routing

Checkmk correctly requested distinct collector names over SSH, but the site key on Nexus was fixed to `/usr/bin/check_mk_agent`. All four host records consequently received Nexus agent output. In particular, Nexus systemd and thread data were attributed to UDR7. This was a monitoring routing issue, not evidence of a router fault.

Rebound the unchanged site key to the host-selecting relay and constrained it to the Checkmk site's private bridge source. The relay uses exact collector names, isolated outbound SSH configuration, strict host-key checking and agent identity validation. Restored the existing Nexus relay key's missing restricted collector authorizations on Tensor and Qubit. No router configuration, thresholds, discovery entries, or notification rules were changed.

Validation: direct relay calls and `cmk --no-cache -d HOST` returned the correct identities for all four hosts, including `Dream-Router-7` for UDR7. The live site key rejected a non-collector command; local probes rejected wrong, duplicate, and malformed agent headers. No service rediscovery was applied.

Rollback: retain the private pre-change copies of the Nexus relay and the Nexus, Tensor and Qubit authorization files. Revert only the affected binding or code after comparing the current files; do not overwrite intervening SSH changes. The previous site binding is known to return Nexus data for every host, so do not treat it as a healthy monitoring fallback. Recheck all four host identities after any rollback.
