# Inventory

Start with [deployments.json](deployments.json). Match an exact `(host, target)` to its repository-relative `source`. One source may serve several targets. For example, both tmux mouse configuration destinations on each host use `shared/unified/tmux/mouse-interaction.conf`. Keep host-specific behavior separate.

The initial metadata captures are in `audit-2026-11-06/`. They cover bounded user executable/configuration paths, local privileged scripts, systemd units, shared agent/editor sources and Qubit launch agents.

Each row includes host, absolute path, modification date, file mode, digest where applicable, Git ownership at capture, static consumer candidates, documentation/manual evidence and exact-copy candidates. A static reference is not proof of runtime execution. An absent reference is not proof that a utility is unused. Third-party wrappers and package symlinks are retained in discovery until classified.

Known consumers also include SSH configuration, shell startup, tmux bindings, Hammerspoon, launchd, systemd, Docker Compose and user-facing CLI calls. `current.json` records prior observations, not installation authority. `excluded` entries are not deployment instructions. For a missing row, check the component's installer and change record before assuming ownership.

Check the source graph from the repository root with `python3 -B -m unittest discover -s tests/nexus -p test_inventory.py`. This is not a live digest check. Follow [the deployment workflow](../docs/workflow.md) for a guarded preview; never replace recorded hashes merely to make a preview pass.

Never use this metadata to delete files automatically. Recheck the current digest before deployment; the capture is dated evidence, not an instruction to overwrite newer work.
