# Tensor GPU scheduler ownership and recovery

Embedding 224 expired unclaimed and Qwen 225 stayed pending with zero attempts.
The live database held `preparing` for the embedding model, with its wallpaper
restore bit set and no holder. The old worker skipped reclaim when the lease
was already abnormal. The broker rejected any abnormal lease and the installed
lease could reconcile `preparing` automatically only when the restore bit was
clear and the fixed memory and process checks passed.

The replacement uses the existing visual standby and FIFO locks. IDLE
admission can reclaim graphics clients each time, including the display
processes if the installed llama model indicates more memory may be needed.
The worker starts models after an exclusive lease commits. A return from
standby prevents new admission and lets the current task finish. The worker
recovers abandoned lease intent and validates saved output before deciding
whether an interrupted claim may retry. The MinerU WebUI uses CPU and its
installed native GPU parser uses the existing FIFO.

## Rollback

Take the existing FIFO worker lock after verifying the scheduler has drained the
live workload. Roll back only the installed paths from this change with the
guarded Tensor installer. Use the predeployment digests recorded in
`inventory/deployments.json`. The previous live lease and systemd adapter blobs
are at `ecca203` on the existing Tensor Stage 3 source branch. Other changed
scripts match the previous deployed sources except where the manifest records
a more recent live digest. Remove the three matching scheduler drop-ins and
reload the user manager. Apply the original WebUI unit environment by restarting
only that service when idle. Preserve both SQLite databases, models, staged
payloads and results.
