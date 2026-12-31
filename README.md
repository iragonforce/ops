# Infrastructure operations

Public infrastructure source for **nexus** (Debian), **tensor** (Arch Linux) and **qubit** (macOS). The published branch is `iragonforce/ops:consolidate`. Git owns source history, not the state of running services. Keep all private inputs and recovery material outside this tree.

## Start a change

1. Read [operating authority](AGENTS.md), then [current state](docs/current/README.md). For Debian services start with the [Nexus service map](docs/current/nexus-services.md).
2. Look up the exact host and target in [inventory](inventory/README.md). Follow the source to its callers and [latest relevant change](docs/changes/README.md). A source filename may differ from the installed command.
3. Work in an isolated checkout. Run the relevant offline checks and follow the [guarded deployment workflow](docs/workflow.md). A Git push does not install a file or restart a service.

## Ownership

- `shared/`: maintained shared configuration, instructions and approved skill sources.
- `hosts/`: host-specific source files; deployment locations remain unchanged unless a record explicitly says otherwise.
- `inventory/`: assets, deployment ownership, backups and evidence dates.
- `docs/current/`: concise current facts with evidence references and pending validation.
- `docs/changes/`: objectives, changes, checks, limits, rollback and revisions.
- `shared/unified/bin/install.py`: previews exact manifest selections and refuses unexpected drift.
- `tests/nexus/`: isolated boot, routing, monitoring and deployment ownership checks. Cross-host tests live in `shared/tests/`.
- `man/`: manuals for maintained executables.

Authentication, live Codex/Hermes databases, raw conversations, environment values, pairing state, Thread datasets, private keys, caches and application data do not belong in this repository. A private repository is not a credential vault.

Independent application repositories and `agent-tools-stage1` retain their own histories. See inventory for ownership; never create nested repositories by copying `.git` directories.

## Completion convention

For a meaningful change, record its objective, affected hosts/files/services, actual result, exact checks/outcomes, pending work and targeted rollback. Commit and push source and records together. A pending physical check, failed check, or failed push remains explicitly pending. Review reliability manually after ten completed infrastructure tasks; no new scheduler is required.
