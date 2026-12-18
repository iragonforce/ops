# Return Tensor's cursor to the ultrawide on standby resume

- Verified: Tensor's awake 3440×1440 output was DP-5. The installed `desktop.py resume-displays` computed its center from current Hyprland logical geometry, recorded `event=resume-cursor output=DP-5 result=placed`, and `hyprctl -j cursorpos` returned `(1720, 720)`. Both displays remained on and no full standby cycle was forced.
- Verified: `standby-key` delegates to `hibernate resume`, which invokes the common stable-display and cursor path after a successful visual standby resume. Ordinary DPMS-only wake does not reposition the cursor. Eight regression tests passed, including re-placement on reconnect, no move for ordinary wake, and scaled/rotated geometry.
- Verified: the scoped installer read back all four deployed targets (`hibernate`, `standby-key`, `desktop.py` and `hibernate.1`) at their manifest digests. No GPU or notification configuration changed.

Inspect `power-state logs` for `event=resume-cursor`. Roll back the exact four targets from pre-change Ops `1943543174775af72d4ec38b2f1ebe0b91194662` after verifying hashes. Restore the old hibernate wrapper before restoring the old shortcut; no compositor reload is required.
