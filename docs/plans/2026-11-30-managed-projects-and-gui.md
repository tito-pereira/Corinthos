# Managed local projects, onboarding and GUI integration

Approved by the owner on 2026-11-30. This plan implements the agreed target architecture and model-potency defaults. It preserves the desktop Main/Project design, native transport, Update and existing Resume behavior.

## Scope

- Ask for per-user/per-machine installation scope. Separate protected engine code from writable application/project data; preserve data during update/uninstall.
- Keep repositories at user-selected external paths. Corinthos stores registration instead of copying source into managed projects.
- Managed projects contain exactly five context documents: PROJECT.md, DECISIONS.md, ARCHITECTURE.md, CURRENT_STATE.md, ANALYSIS.md; testing/, AGENTS.md, CLAUDE.md and agents/ contain the remaining project material.
- Global state/corinthos.sqlite3 catalogs projects. Project agents/state/application.sqlite3 owns registration, planning, reports and telemetry. agents/state/checkpoints.sqlite3 owns LangGraph checkpoints. Graphify caches belong in agents/cache/.
- Shared deterministic Python create/ensure and import operations, graph-first analyze-project, retained resumable failed imports, controlled discard and last-good re-import preservation.
- Preserve user-authored context and descriptions. Static import does not execute repository scripts or modify source. Analyses carry repository/source/input provenance and freshness.
- Keep source tests/CI intact. Managed testing definitions run against the registered repository; explicit synchronization makes selected definitions available to remote CI.
- Idea List opens a decisions list; Task List opens an implementation-group list. Both show Nothing Yet when empty. Execute Task opens a group selector and sends selected groups to codemaster.
- Independent group worktrees, ordered task attempts, deterministic validation, PR candidate publication and serial codemaster integration against current main. Preserve task/report/checkpoint history during explicit migration from older layouts.
- Apply approved High defaults to analyze-project, add-group reasoning, create-steps-list, codemaster assessment, create-feature, implement-feature, review-feature, guide-feature and code-updater. Medium for docs-updater and confirmed-decision summarization. Python operations require no independent model. Ponytail guidance inherits its caller. Keep concrete provider mappings blank/configurable; remove market-analysis.
- Refresh documentation, repository description and standalone internal-engine export with the implemented capabilities and honest verification limits.

## Implementation units and ownership

1. Managed storage: new projects module, catalog/registration/provisioning/recovery, EngineStore managed path support and explicit legacy migration; behavioral storage tests.
2. Skills and potency metadata: target skill definitions, stale skill removal, manifests, curated export and tests. This unit owns only resource/skill/export surfaces.
3. Analysis and engine: graph-first onboarding analysis, model resolution in request context, external source/worktree paths, validation/candidate/serial integration and engine CLI; focused engine/onboarding tests.
4. GUI: shared Python onboarding, retained failure/retry/discard views, SQLite summaries and explicit group selection/dispatch. Retain conversation/native/Update contracts; focused backend/frontend/native tests.
5. Installation and lifecycle: user/machine scope, engine/data separation and preservation, installer checks and documentation.
6. Integrate and verify: inspect complete diff, relevant Python/frontend/native tests and builds, browser check, independent review, manual engine export, durable evidence and authorized GitHub delivery.

## Shared storage contract

The managed-project module is corinthos.projects. Its ProjectCatalog(home=None) resolves CORINTHOS_HOME or per-user Corinthos data and exposes create(name, description='', repository=None, project_id=None), get(project_id), list(), register_repository(root, repository), import_project(repository, name=None, description='', analyzer=None), retry_import(project_id, analyzer=None), discard_import(project_id), relink(project_id, repository), and migrate(root). Project dictionaries carry project_id, root, name, description, repository, status and import_error. Authoritative repository paths live in project application SQLite; the catalog owns identity and root. Static creation can use no repository yet. Import accepts a callable analyzer(project) returning a mapping of permitted context-document updates with metadata; analysis publication and retained job errors are Python-owned. Other modules load a managed project via read_project(root), with is_managed(root) detection; legacy workspace behavior stays explicit until migration.

## Verification

Prove provisioning is idempotent and preserves authored files, external repositories are unchanged, identities/relinks are stable, fixed context membership is retained, application/checkpoint/cache paths are separate, failed imports retain descriptions and retry successfully, failed re-import preserves last-good documents, discard preserves existing/user-added content, and graph reuse invalidates on relevant source/input changes.

Prove GUI summaries/empty states, selected-group dispatch and stale-project binding through real backend contracts and frontend tests. Prove default potency/inheritance resolution without inventing provider models. Prove candidate validation/serial integration invalidates on base/head changes. Run existing cancellation/process ownership and Update exclusion coverage around changed paths.

Previously present Cargo.toml and uv.lock changes are unrelated and must not be overwritten or included. Earlier blank-potency/resource edits are explicitly approved input to this batch and have been backed up outside the repository. No worker may write Git's index or make canonical commits.

## Excluded ideas

Live admission of additional groups, automatic per-merge code/docs updates, Atlas, interactive project graph UI, evaluator twins and hosted/provider scheduling remain parked. No permanent cloud services are introduced.

## Owner validation clarification

On 2026-11-30 the owner explicitly waived visual testing and will perform it personally. Functional button behavior, project binding and internal engine/storage correctness remain required automated acceptance criteria. A visual browser/desktop pass is not a delivery gate for this batch.
