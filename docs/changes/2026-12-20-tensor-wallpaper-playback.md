# 2026-12-20 — Tensor Wallpaper Engine recovery

Verified published implementation 66fa7d51d92951e47a3947586e484801d5cd93e4 on consolidate. Updated the existing picker launcher for the changed Steam UI, validated all hooks before one replacement, bounded a failed selection retry and scoped a fullscreen exception to Hermes. Updated deployment digests. No replacement desktop service or global disable of fullscreen pausing.

Checked both installed script hashes, the transformed local UI with Node syntax validation, desktop entry and mapped picker window, per-output selection updates, final layer presence and motion under fullscreen focus. The original load failure did not recur on restart; its underlying cause remains undetermined. All 43 wallpaper tests passed. No Steam assets or per-user choices included. See `docs/current/tensor-wallpaper-playback.md`.

Rollback: restore the prior script versions after comparing live digests and restart the user sync service only while awake and outside GPU admission. Restore the protected pre-change UI only if it still matches the same Steam build; otherwise use Steam file verification. Leave user selections intact.
