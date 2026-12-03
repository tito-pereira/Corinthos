---
date: 2026-12-02
status: queued
implementation: not-started
---

# Next implementation batch

This index records the owner's queued planning scope. Saving/approving these plans is not authorization to start execution in the current turn.

1. [Import language support](2026-12-02-queued-import-language-support.md): package SQL parsing, capability preflight and recoverable diagnostics. Limited-analysis mode remains a separate unresolved design option.
2. [Approved repository modes](2026-12-02-proposed-repository-modes.md): shared engine; Owner user-authorized GitHub integration; Collaborator one PR per orchestrator/group; No Repo real managed local Git; SQLite policy and verified GitHub capabilities. Establish source ownership/publication strategies before mode-dependent Trash/restore behavior.
3. [Project actions and lifecycle](2026-12-02-queued-project-actions.md): Add New Idea, separated Delete Project, available-tile Create/Import/Restore buttons (Restore disabled when Trash is empty), logical Trash/Restore, stopped tasks and approved connected-project Maintain/Update behavior. Update can replace conflicting local code from verified GitHub main after staging; preserve authored managed context/history and archive old tasks. No Repo retains its canonical source until Permanent Delete and skips GitHub update prompts.

GitHub modes retain external source repositories through Trash. No Repo retains its managed source. Logical Trash keeps all managed project paths stable, with lifecycle state in the catalog; it is not a physical move into another directory. Source-mode migrations must be explicit.

No production code, skill, runtime, dependency, database or credentials changed while recording this batch. No tests, installs, repository publication or execution have started.
