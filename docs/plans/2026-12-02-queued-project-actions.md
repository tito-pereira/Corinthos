---
date: 2026-12-02
status: queued
implementation: not-started
---

# Queued: Idea List creation and Delete Project action

## Owner-requested additions

Add these to the next implementation ideas, without implementing them:

- Add an **Add New Idea** button inside the **Idea List** window. Form fields and exact submission behavior remain for later design; use the existing project-bound idea mechanism when specified.
- When a project is selected, show **Delete Project** below **Execute Task**. Use the same visual treatment as **Idea List**, with a slightly larger gap above Delete Project than between the other project actions. Preserve the achromatic interface.
- Clicking an available Atlas tile opens a window with three buttons: **Create Project**, **Import Project**, and **Restore Project**. Keep Restore Project visible but greyed out and disabled when the current catalog has no trashed projects. When Trash is nonempty, Restore Project opens the trashed-project selection/restoration flow, retaining the clicked slot as the requested destination and the restored project's original identity. Recheck availability before completing restoration. Listing Trash/availability must not invoke an agent; loading or catalog errors must not be reported as an empty Trash.

This outline accompanies the queued import-language support plan; the graph-before-analysis sequence is already implemented and requires no extra skill stage.

## Approved restore rules - implementation deferred

The owner explicitly approved on 2026-12-02 that old tasks remain stopped after restoration. Restoring a project must not resume archived tasks or workers automatically; any later execution is a separate explicit action after current-source validation. This is queued for the next implementation batch, not started.

The owner also approved using the stored GitHub remote address and saved commit-history information as repository-identification clues. The local path locates a candidate repository; compare that repository's locally configured remote identity to the remote recorded in Trash, then examine available commit continuity. Retain a credential-free remote identity and commit identifier rather than a source/history copy. These clues do not establish unchanged business purpose. Exact match thresholds, incomplete-history/non-Git handling and confirmation behavior remain design questions.

## Approved Restore window and update behavior - not started

After repository identification, when GitHub main has advanced relative to the selected local checkout, show a Restore window with two choices:

| Choice | Behavior |
| --- | --- |
| **Maintain Local Version** | Restore the retained Corinthos project using the existing local checkout, context and graph. Keep stopped tasks untouched. Do not update source, archive tasks or automatically refresh context in this mode. |
| **Update Local Version** | Update the selected local checkout from the identified GitHub repository's main branch. If a normal update fails because of conflicts or incompatible local changes, replace the entire local code checkout with a verified fresh copy of that main revision, as explicitly requested by the owner. After source update succeeds, archive old stopped tasks and refresh Graphify, analysis and technical documentation. |

The owner explicitly approved both choices, archiving old tasks instead of deleting their history, preserving authored project descriptions/historical decisions, and the destructive local-code replacement fallback on 2026-12-02. This supersedes the earlier proposal to stop on local conflicts. All execution remains stopped. Closing the window cancels without changing the Trash entry.

Window copy must state before Update is chosen: **If the normal update fails, the local code checkout will be replaced with GitHub main. Local-only changes, commits and files inside that checkout may be lost. Corinthos-authored project descriptions and historical decisions are retained.** Selecting Update includes this fallback; no second approval flow is being added by this plan.

### Required sequence and scope

1. Revalidate the project/repository binding and resolved checkout root, exclude active users/workers and new admissions, and identify the intended GitHub main revision. Replacement is limited to this checkout; do not touch the managed Corinthos project folder, protected engine, unrelated paths, external linked Git storage or remote branches/PRs. Linked/nested worktrees and embedded data require an explicit supported boundary rather than a broad recursive operation.
2. Obtain and verify the replacement source at a pinned main commit before removing usable local source. Try the normal clean update to that main revision, without creating an implicit merge that retains divergent local code; if it cannot complete, use the staged fresh main checkout for the owner's requested replacement. Authentication, download, missing-main or verification failures cannot trigger deletion without a valid replacement. Failed publication must be recoverable rather than leaving an empty/half-replaced checkout. Record the exact selected main commit, since GitHub may advance again during the operation.
3. Only after code update/replacement succeeds, archive old tasks out of the active list, retaining attempts/reports/history and invalidating old pending Apply/integration actions. Do not delete SQL history, restart workers or apply old patches.
4. Refresh Graphify, analysis and generated technical documentation against the resulting local source and verify source freshness before publishing. Preserve user-authored descriptions and historical decisions in the managed Corinthos folder; retain historical reports and propose changes to authored documents rather than silently rewriting them. Repository documentation follows the selected GitHub main revision, distinct from preserved Corinthos context.
5. If analysis fails after code update succeeds, retain that successful source update and all historical/managed data, explicitly mark technical analysis incomplete/stale, and offer recoverable retry. Do not claim that the source rolled back or that analysis is current.

## Delete Project - accepted direction and open behavior

The requested button placement is recorded. The owner accepted Corinthos Trash and restoration as the planning direction on 2026-12-02; implementation is still explicitly deferred. Detailed retention, restoration and confirmation rules remain open. Recommendations to debate:

- A deterministic Python project operation owns removal; GUI/CLI invoke the same project-ID-bound operation. Existing discard_import handles only new failed imports and is not a general deletion API.
- Preserve connected projects' external repositories, Git history and remotes. Use the approved logical Trash lifecycle: retain the managed project folder at its stable physical path, hide it from active selection/execution and offer Restore. Retain No Repo's managed local source until explicit Permanent Delete. Retention duration and purge recovery details still need design.
- Require confirmed inactivity before removing state. A cancellation request alone does not establish that workers stopped. Prevent new admissions during removal and retain recoverability if cleanup fails.
- Unregister the project and clear its recent/selected UI references, return its conversation to Main, and free its Atlas slot. Keep other project positions and existing occupied outer-ring cells visible.
- Consider one confirmation naming the affected project and data scope. Trash/Restore is the accepted direction; confirmation, purge and restore details below are proposals, not implementation authorization.

## Restore and changed repositories - proposals for discussion

- Restore reactivates the archived project's existing identity and history; it does not apply its context to an arbitrary current/new project. Keep Restore in the Trash workflow, distinct from creating a fresh project.
- Trash contains no repository copy. Maintain leaves repository files unchanged; the explicitly selected Update option may replace the local checkout under the approved procedure above. Revalidate the repository binding/source before relying on current technical context.
- For Update, or later explicit analysis of continuing source with edits, keep history, invalidate stale structural evidence and refresh Graphify/technical analysis. Maintain performs no automatic context refresh. Preserve authored context and historical decisions; refreshes must expose stale/conflicting findings and use the existing proposal-preserving publication behavior. Do not automatically resume archived tasks or workers.
- A matching folder path or remote URL alone does not establish project continuity. Git history and saved source metadata can provide evidence, but rewritten history, non-Git repositories and completely repurposed repositories can remain ambiguous. Do not claim deterministic or AI-based proof of business identity.
- If the repository is missing, replaced, unrelated or already bound to another active project, do not silently relink, overwrite current context or merge histories. Offer explicit relinking to the original repository, viewing archived context without execution, or creating a fresh project for unrelated code. Exact confirmation and conflict behavior remain to be agreed.
- Decide restored Atlas placement/capacity separately; another project may have occupied the original slot. Keep other project identities and positions stable.
- A failed restore or reanalysis must retain recoverable archived data and must not create two active copies of one identity. Archived requests, patches and integration candidates remain historical until explicitly revalidated for current source.

## Additional changed-source considerations

After identity continuity is resolved, restore historical Corinthos data and compare the actual local worktree and analysis inputs to the retained fingerprints, including uncommitted changes. Unchanged evidence may be reused only when verified; changed source requires refreshed structural/technical analysis with current provenance before it is treated as current. Preserve authored context and old decisions/reports, expose conflicts through proposals and keep all archived tasks stopped.

Maintain leaves source unchanged; Update explicitly authorizes synchronization and the replacement fallback described above. No automatic source update occurs outside that choice. Locally cached origin/main is not proof of fresh GitHub state. Recheck source freshness before publishing analysis or admitting later work. Failed refreshes retain recoverable data with explicit stale/incomplete status; the exact allowed operations in that state remain undecided.

Read-only evidence at source8245692: src/corinthos/projects.py:690; src/corinthos/gui.py:745; src/corinthos/runtime.py:584 and658; src/corinthos/worker.py:130; apps/desktop/src/AtlasCanvas.tsx:28; apps/desktop/src/App.tsx:612.

The owner subsequently approved [repository modes](2026-12-02-proposed-repository-modes.md), including logical Trash, one collaborator PR per orchestrator/group and No Repo local Git. This resolves the prior physical-move proposal: keep managed project paths stable. The approved GitHub Maintain/Update window applies only to connected projects; No Repo restores its retained local source with tasks stopped. See the [next batch index](2026-12-02-next-implementation-batch.md).

## Future acceptance topics

Verify idea creation targets the selected project's authoritative SQLite state and refreshes the list. For deletion, verify repository preservation, active-worker exclusion, identity/slot handling, failure recovery and the eventually agreed retention/confirmation behavior. No tests or implementation have started.

For available-tile actions, verify all three buttons remain visible, empty Trash disables Restore for mouse/keyboard activation, nonempty Trash enables selection, the selected slot is preserved without changing other project positions, and concurrent slot/Trash changes are revalidated. These are future checks only.

Future Update checks must use disposable repositories: Maintain unchanged; clean update; local-conflict replacement; explicit handling of local-only files; failed download with no source deletion; interrupted swap recovery; no task archival before source success; preserved managed documentation/history; failed analysis after successful update; no remote writes; no automatic task execution. These are future verification requirements, not tests run now.
