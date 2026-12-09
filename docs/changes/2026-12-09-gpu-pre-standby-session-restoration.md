# Tensor GPU application recovery: capture before standby

Status: feature branch only. No live purge or end-to-end restoration test has been performed.

## Root cause

The former GPU inventory was captured only when the reclaimer needed VRAM.
It did not represent what was open when the user entered standby. After wake,
`restore-request.json` was replaced by the latest epoch, potentially
superseding an older deferred restoration. Replaying every older journal would
revive applications deliberately closed before a newer standby.

## New behavior

- Before display DPMS-off, save a private process/window presence inventory
  under `/run/user/$UID/gpu-app-checkpoints/pre-standby-session.json`.
- Do not persist window titles, command lines, or dynamic launch commands.
- Bind this inventory to the final standby-marker epoch before the GPU queue
  can begin reclamation.
- On successful resume, while the standby lock is still exclusive, supersede
  older restoration workers. After releasing it, create a transient worker for
  the latest captured session.
- Wait for the GPU lease to return to normal with no holders, then dispatch
  *only* allowlisted applications that were present at standby entry, are now
  missing, and are not already represented by a new window/process.
- Reserve every launch attempt in a private epoch-bound journal before
  dispatch; a crash cannot cause duplicate relaunches.
- The OpenRGB SDK server is *not* itself proof that the GUI was visible. Restore
  an OpenRGB GUI client only if a GUI window was captured. Do not restart or
  replace the already-running server.
- Linux Wallpaper Engine and its explorer.exe helper are excluded entirely.
  Neither is inferred from old reclamation journals.
- Existing application-specific GPU reclaimer protections remain unchanged.

Supported allowlisted identities: Ghostty, Zen Browser, Telegram, Bitwarden,
ChatGPT, Proton Mail, Hermes Desktop, Steam, SwayNC, and a visible OpenRGB GUI.
Actual launch success is not established by mocked tests.

## Current user session

Prior journals show historical SIGTERM and exit observations, but the newest
wake epoch has no matching journal. This change **does not** replay historical
terminations; closed applications must be opened once before the next standby
if they are to be included in the new pre-standby inventory.

## Validation / deployment

1. Apply the patch in the isolated `feat/gpu-app-checkpoint` worktree.
2. Run the dedicated checkpoint, session, wake, and restoration tests. Run the
   full shared test suite before merging or deploying.
3. Check installed script vs committed source and verify no standby marker.
4. Deploy only with atomic replacement and an immediate rollback facility.
5. Verify the OpenRGB GUI command and each installed launcher before the first
   controlled live recovery test; do not use full `vram-purge --max` as a test.
