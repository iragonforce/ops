# Nexus NFS recovery

The `storage-shares` oneshot stopped partway through its bind loop because `/mnt/bulk/data/documents` was absent. The `nfs-server` dependency did not start and TCP 2049 was refused from Tensor. The `bulk` and `fast` ZFS pools were both ONLINE.

Suspended only the standalone bulk documents bind and explicit export. No substitute source was created or exported. The separate fast documents share remains in service. The tracked script also reconciles the three already-retired fast binds (`photos`, `pics`, and `claude-shared`) with the deployed baseline so the tracked script does not reintroduce them.

Validation: `bash -n` and `git diff --check` passed; both units were active with successful results on Nexus; TCP 2049 accepted a client connection; `exportfs -s` showed fast documents but not the standalone documents export; Tensor enumerated entries from its existing bulk, fast, and fast/documents NFS paths without remounting. No reboot or write test was performed.

Inspection: `systemctl status storage-shares nfs-server`, `findmnt --mountpoint /srv/nfs/fast/documents`, `exportfs -s`, and an end-to-end read from an existing authorized client. Roll back the two managed files as a pair using the captured pre-change files on Nexus. The pre-change configuration cannot provide normal service until the missing bulk documents source is restored and verified. Do not replace it with an empty directory or with the fast dataset.
