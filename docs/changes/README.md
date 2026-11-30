# Change records

Authoritative location: host `~/ops/docs/changes`; main Nexus Hermes `/opt/data/workspace/ops/docs/changes`, in public `iragonforce/ops`. Original private history remains in `iragonforce/ops-private` and Hermes `/opt/data/workspace/ops-private`. Copies of this pointer in legacy kit locations are not separate changelogs. Their prior contents remain in private history and backup branch `unified-infra-2026-11-06`.

Use Git commits for routine history. Update current-state documentation when operational facts change materially. Add a concise dated record when a decision, verification limit, recurring failure or rollback needs explanation. Skip standalone reports, plans, READMEs and man pages for temporary one-off work. Keep operator documentation for retained utilities.

Record the objective, affected targets, actual changes and verification. Include relevant limitations, deployment status and recovery references. Use the containing commit as the revision and cite related commits when needed.

Recent records:

- [Hermes public ops cutover](2026-11-23-hermes-public-ops-cutover.md)
- [Native knowledge and capability consolidation](2026-11-06-knowledge.md)
- [Source adoption and deployment](2026-11-06-source-adoption.md)
- [2026-11-06 inventory and ownership baseline](2026-11-06-baseline.md)
