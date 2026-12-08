# Tensor launcher focus and startup workspaces

The Hyprland catch-all routed almost every window to workspace 5 without
focusing it. Removed global app-to-workspace routing and enabled normal
activation focus. Super+Space still opens Walker. Explicit window styling
and monitor workspace assignments were retained; workspace 6 is assigned to
the ultrawide.

Startup placement is now attached to launches from
`hosts/tensor/files/.config/hypr/scripts/session-start.sh`: terminal 1,
Obsidian 2, Zen 3, Steam 4, ChatGPT 5 and Hermes Desktop 6. The existing
workspace 5 utilities and secondary btop remain startup launches. ChatGPT
and Hermes can detach from their launch PID, so the startup script waits a
bounded time for each app ID and moves the matching window once, without
following it or installing a persistent rule.

On Tensor, Bash and Lua syntax validation passed; Hyprland 0.57.2 reported
`config ok`, reloaded without config errors, and reported activation focus
`true`. A test window took focus on the current workspace (2), and a silent
placement test opened on workspace 6 without switching from 2. Both desktop
apps launched; the startup placement helper put their actual windows on 5
and 6 as verified using `hyprctl -j clients`. No full logout/login cycle or
physical shortcut test was performed. Deployment applied the scoped Lua diff
to the live copy, preserving unrelated local differences.

Rollback: restore the pre-change versions of the two affected files and
reload Hyprland (no logout required). To preserve unrelated live edits, use
the pre-change copies kept on Tensor for this deployment, or reverse the
scoped diff rather than replacing the whole live Lua file from Git.
