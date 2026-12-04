---
date: 2026-12-02
updated: 2026-12-03
status: queued
implementation: not-started
---

# Next implementation batch

This index records queued planning and retains the original batch as dated history. Saving/approving a new outline is not authorization to start execution in the current turn.

## Next queued implementation - 2026-12-03

- [Concurrent project operations and Atlas polish](2026-12-03-next-batch-project-concurrency-and-atlas-polish.md): allow Create/Import/Restore for other projects while background work continues, with per-job state, durable slot reservations and shorter restore catalog locks. Also remove duplicate Workspace text and zoom guidance; frame the logo; preserve tile/logo colours in dark mode; move zoom right with bounded display titles and safe panel clearance; show `Main Chat` or the project name only. Planning approved; implementation not started.

## Earlier import/UI batch - delivered locally 2026-12-03

The following plans were delivered locally at installed/source a6b1e31 and published in PR25, including the subsequent Dark Mode/Workspace follow-up. They remain dated planning history, not duplicate queued work.

- [Import feedback and Atlas controls](2026-12-03-import-feedback-and-atlas-controls.md): the owner authorized all current items after planning. Includes the query correction below, stage-based percentage/clockwise loading circle, background dialog dismissal, supplied Settings icon and Workspace-style control panels. This unified plan governs execution; progress belongs in Git/work records.

- [Import query outcome correction](2026-12-03-queued-import-query-outcomes.md): original scoped outline for valid no-match semantics, bounded structural context/fallback and guarded Retry. It is included in the subsequently authorized unified plan above; its earlier planning-only notice is historical.

## Earlier batch - delivered 2026-12-03

The following three outlines preserve their original planning state. Their approved implementation was delivered through PR24/main643d99a; they are not queued for duplicate execution. The separate optional limited-analysis design remains unresolved.

1. [Import language support](2026-12-02-queued-import-language-support.md): package SQL parsing, capability preflight and recoverable diagnostics. Limited-analysis mode remains a separate unresolved design option.
2. [Approved repository modes](2026-12-02-proposed-repository-modes.md): shared engine; Owner user-authorized GitHub integration; Collaborator one PR per orchestrator/group; No Repo real managed local Git; SQLite policy and verified GitHub capabilities. Establish source ownership/publication strategies before mode-dependent Trash/restore behavior.
3. [Project actions and lifecycle](2026-12-02-queued-project-actions.md): Add New Idea, separated Delete Project, available-tile Create/Import/Restore buttons (Restore disabled when Trash is empty), logical Trash/Restore, stopped tasks and approved connected-project Maintain/Update behavior. Update can replace conflicting local code from verified GitHub main after staging; preserve authored managed context/history and archive old tasks. No Repo retains its canonical source until Permanent Delete and skips GitHub update prompts.

GitHub modes retain external source repositories through Trash. No Repo retains its managed source. Logical Trash keeps all managed project paths stable, with lifecycle state in the catalog; it is not a physical move into another directory. Source-mode migrations must be explicit.

This latest update records queued planning only. It changes no production code, skill, runtime, dependency, database or credential, and runs no tests or installer. Earlier delivered batches retain their separate execution/publication evidence.
