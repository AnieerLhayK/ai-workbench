# ai-workbench maintenance

This package owns personal helper source, tests and portable documentation.
In an authoritative Workspace checkout, inherit root governance, register its
task before writes and resolve `ai_workbench_development`; real integration and
public projection changes use their dedicated routes. Host commands and task
records apply only there. In a standalone clone, inspect Git state and follow
the clone's task/permission rules. Develop and run the README's simulated tests
without a Workspace CLI or private host files. External contributions return
to Workspace for review and synchronization by its registered publisher.

Read [the maintenance contract](shared/maintenance.md) before changes. Load
[the maintenance skill](skills/ai-workbench-maintainer/SKILL.md) when developing,
testing or preparing a projection. It has no general platform projection.
DeepSeek Desktop and CLI may bind it as an acting skill through their separate
Workspace registrations and shared runtime guard.

For trial cards, bound CLI, assistant proposals, approvals and confirmed commands, read
[experiment-box](docs/experiment-box.md) for its storage, launch and native
acceptance contracts; it is a separate entry from muti-ai.

For e-Diary read [its contract](docs/e-diary.md). It is a separate Qt entry with
single-current diaries, summary revisions, bounded evidence collection and cancellable generation jobs.
Its task-submitting Adapter must not change the existing terminal launchers'
handoff-only contract. Demo must not read real sessions, roots or live styles.

For e-Chatter read [its contract](docs/e-chatter.md). Its React interface runs in
QtWebEngine through a private WebChannel. Test browser interactions first, then
native bridge and portable runtime. It owns separate local data and adapted
engineering resources; never modify character-system or imported originals.

For terminal actions read [project terminals](docs/project-terminals.md): dispatch
semantics, project preferences and optional local configuration. Verify new/resume
commands without submitting model tasks. Terminal actions use launch/observe;
service controls use start/stop/observe. Real terminal opening requires local
process authority, while simulated testing requires no provider account.

For registered external tools (catalogued non-assets such as PaperDesk) read
[external tools](docs/external-tools.md) and `src/ai_workbench/external_tools.json`. Keep external
tool source, dependencies and host paths outside this package and its public
projection; store host launch paths only in the external `config.json`.

Keep demo mode explicit. Preserve independent tool state and callback-based
completion. Local deployment and real controls use their own approved host task;
ordinary maintenance does not grant process, account or external authority.
Do not claim a timer completion or a live installer verifies service readiness.
Keep temporary outputs outside source, in host staging or an external temp
directory. Delivery evidence must identify runtime, relevant tests, native
review for GUI changes, payload checks for export changes and unverified real
integration. Read the skill's projection workflow when changing public contents.
