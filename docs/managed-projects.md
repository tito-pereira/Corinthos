# Managed projects

Corinthos installs its application under a protected `engine/` directory and keeps project data separately. Windows setup asks for current-user or machine-wide installation; `install.ps1 -Scope User` and `-Scope Machine` select explicitly. Machine installation requires administrator rights. Application updates and uninstall preserve project data and external repositories.

The default writable data home is the user's Corinthos state directory. `CORINTHOS_HOME` or the managed CLI's `--home` selects a separate catalog. A machine-wide installation shares application binaries, while each user retains their own projects, provider configuration and state.

```text
Corinthos data/
  state/corinthos.sqlite3
  projects/<project-id>/
    context/
      PROJECT.md
      DECISIONS.md
      ARCHITECTURE.md
      CURRENT_STATE.md
      ANALYSIS.md
    testing/
    AGENTS.md
    CLAUDE.md
    agents/
      state/application.sqlite3
      state/checkpoints.sqlite3
      cache/
      Repo Simulation/        # canonical Git source for No Repo projects only
```

The catalog owns project IDs, lifecycle state and managed-folder locations. Per-project application SQLite owns the authoritative repository path, source mode, GitHub verification, ideas, groups, decisions, tasks, attempts, reports and telemetry. LangGraph checkpoints are separate. Connected source repositories stay at their selected external paths. No Repo owns real Git source under `agents/Repo Simulation/`; importing with `--mode no_repo` copies ordinary source there without changing the original. Additional artifacts and proposed context updates belong under `agents/`, never new context filenames.

The same global catalog stores owner-bound project-operation source and slot reservations. Short catalog sections admit and publish work; slow Git operations and analysis retain per-project/source ownership outside that shared lock. Atlas revisions include reserved slots. Lock ownership identifies live work without a timeout; interrupted source recovery keeps its source blocked while releasing the slot for unrelated projects. An incomplete checkout cleanup retains the updated source and authored context in Trash for Restore retry.

## Provisioning and import

```text
corinthos project create --name Example --description "Project purpose" --repository REPOSITORY
corinthos project import --repository REPOSITORY --description "Project purpose"
corinthos project list
corinthos project show --project-id PROJECT_ID
corinthos project retry --project-id PROJECT_ID
corinthos project discard --project-id PROJECT_ID
corinthos project relink --project-id PROJECT_ID --repository NEW_REPOSITORY
corinthos project analyze --root MANAGED_PROJECT
corinthos project migrate --root LEGACY_WORKSPACE
```

Creation is deterministic Python. Without an external repository it creates a No Repo project with a canonical local Git main; external creation/import defaults to Repo Collaborator. `--mode repo_owner`, `--mode repo_collaborator` or `--mode no_repo` chooses explicitly. Public project operations still require paid-account verification, including No Repo execution. Import performs static technical analysis. Add `--provider NAME` to import, retry or analyze to use a connected native provider; without one, the report explicitly contains Graphify structural findings without model inference. No repository scripts, dependency installers, tests or builds run during static import.

The user description remains in PROJECT.md. Generated architecture/current-state/analysis updates preserve authored content; changed documents become retained proposals rather than overwrites. Failed first imports retain their identity, description, progress and error for Retry. Failed re-import preserves the last good project and context. Discard removes only explicitly owned incomplete material and retains authored/unexpected content. Interrupted publication is journaled and recovered before retry.

Explicit migration backs up the older application/checkpoint databases into the managed layout, retains immutable histories and original source, and interrupts stale copied worker requests. It does not silently execute or delete the old project. Relink is the explicit operation for a moved repository.

## Technical analysis

`analyze-project` is the internal High-potency analysis skill. Graphify reuses a valid source generation or rebuilds stale/missing code structure; targeted source reads can supplement graph evidence. The report records project/repository identity, source revision and content fingerprint, graph generation, relevant input fingerprint, timestamp and requested/reported model where available. ANALYSIS.md is the current readable view, with reusable history in application SQLite. Technical output does not establish undocumented business intent or prove tests passed.

A generic query can find no matching nodes in a valid nonempty graph. That verified no-hit receipt remains a completed query, with bounded structural context supplied separately from matched-query output. Shared agent instructions accept that outcome without forcing a blocked response. Actual extraction/query errors, stale identity and genuine analysis blockers still retain an incomplete import for Retry.

When Graphify's pinned classifier finds no supported code, import records a verified no-code inventory rather than claiming successful code extraction. Initial planning can use the owner's context; adding code triggers real extraction. Analysis activity is kept separate from Codemaster execution history.

SQL parsing is packaged with the pinned Graphify distribution and checked before extraction. Missing supported-language parsers or partial extraction are actionable retained import failures; they are not treated as an empty successful graph. Retry after repairing the installed parser capability. No limited-analysis fallback is enabled.

## Repository policy and integration

All three modes use the same task engine, candidate checks and evidence. Repository policy is a ceiling on what Corinthos may publish; it is separate from the signed-in GitHub account's actual permissions. GitHub credentials stay with GitHub CLI. Corinthos stores credential-free account/repository identities and verification metadata in SQLite. Windows installation bundles a pinned GitHub CLI; the standalone engine can use an installed `gh`.

```text
corinthos project repository --root MANAGED_PROJECT get
corinthos project repository --root MANAGED_PROJECT set --mode repo_owner
corinthos project repository --root MANAGED_PROJECT connect
corinthos project repository --root MANAGED_PROJECT verify
corinthos engine integrations --root MANAGED_PROJECT
corinthos engine integrations --root MANAGED_PROJECT --cursor NEXT_CURSOR
corinthos engine authorize-integrations --root MANAGED_PROJECT --candidate CANDIDATE_ID
corinthos engine reconcile-integrations --root MANAGED_PROJECT
```

Repo Owner retains tested candidates awaiting explicit user authorization. Authorization rechecks the policy, account, repository and candidate evidence, then uses GitHub's normal merge path and permissions/rules. Repo Collaborator publishes one pull request per accepted group/orchestrator and awaits its maintainer; it never updates upstream main through the core. No Repo needs no GitHub connection: Python fast-forwards its actual local main to the exact tested candidate and keeps the checkout/index consistent. `--local` remains a separate validate-only option in every mode.

Candidate pages retain stable ordering when a result changes. Reconciliation checks an already requested merge against its bound PR, tested tree and ancestry; it never sends another merge request. Queued or uncertain outcomes remain labelled until verification succeeds. Archived records retain their original integration outcome separately from archival and cannot be authorized again.

Changing a policy invalidates old prepared requests. Source migrations are explicit; selecting a different mode must not silently move or delete source. Native AI clients retain their ambient OS/MCP capabilities: the core's publication policy is not an operating-system sandbox.

## Trash and restoration

Delete Project moves a project logically into Corinthos Trash. Its managed path stays stable, its Atlas slot becomes free, and its source, authored context, SQL histories and stopped work remain retained. Active or queued project work must stop before deletion/restoration/purge. A trashed project cannot be admitted for ordinary execution or resurrect through recents.

```text
corinthos project trash --project-id PROJECT_ID
corinthos project trashed
corinthos project restore-inspect --project-id PROJECT_ID
corinthos project restore --project-id PROJECT_ID --strategy maintain --atlas-slot 0
corinthos project restore --project-id PROJECT_ID --strategy update
corinthos project purge --project-id PROJECT_ID --confirm
```

Restore retains the original project identity and checks the chosen slot again. For connected source, stored GitHub remote identity and commit lineage are identification clues; a folder name alone proves nothing. Missing or unrelated source asks for a new path, cancellation or permanent deletion. `--repository NEW_PATH` supplies a replacement location to inspection/restoration.

Update requires matching retained and current GitHub identity; local and other non-GitHub origins remain eligible for Maintain. The checkout must be the actual bound repository root. Nested Git repositories/worktrees are preserved by refusing unsupported replacement or recovery cleanup. Dead operation records are reconciled from ownership before lifecycle recovery; live workers and genuine startup queues still exclude changes.

Maintain Local Version preserves local source, context and stopped task records. Update Local Version downloads and verifies a pinned remote main before changing usable source. A clean main can fast-forward; conflicts, local changes or divergence use the approved replacement of the local checkout with the staged main. This discards local code in that checkout. After source succeeds, old groups/tasks are archived and stale integration actions invalidated; attempts/reports remain. Graphify and generated technical context refresh, while authored project purpose, decisions and documentation edits remain retained. A refresh failure keeps the new code in recoverable Trash with an explicit incomplete result; Retry Update must finish analysis before active use.

No Repo restores its retained canonical local source without a GitHub update choice. Permanent deletion is restricted to an inactive, owned managed project root. It deletes No Repo's canonical source along with project data; external repositories are always preserved. Interrupted source swaps and deletion retain recovery state for retry.

Archival preserves terminal run status, original error and whether output was actually integrated. A separate archive marker prevents applying old output after Update. Cancellation reaches the default technical analyzer; cancelling after source replacement retains that successful source and recoverable project data.

## Testing and CI

Project-wide definitions live in `testing/`; check output belongs under `agents/testing/`. Configure native argument vectors explicitly:

```text
corinthos project testing --root MANAGED_PROJECT set --name unit --command-json '["python","-m","pytest"]'
corinthos project testing --root MANAGED_PROJECT list
corinthos project testing --root MANAGED_PROJECT remove --name unit
corinthos project validate --root MANAGED_PROJECT
corinthos project validate --root MANAGED_PROJECT --group GROUP_ID
corinthos project testing --root MANAGED_PROJECT sync --path .github/workflows/check.yml
```

Use executable paths available in the provider/check environment. Validation executes actual configured commands against the registered repository or bound worktree; absent checks produce a blocked result. CI synchronization copies only explicitly selected definitions from `testing/.github/workflows/` or `testing/tests/corinthos/` into the external repository. Differing existing files are preserved for explicit resolution. Remote CI reads these version-controlled files rather than an inaccessible local managed folder.

## Skill potency and provider adapters

High defaults cover technical analysis, group decomposition, task planning/specification, implementation, review/guidance, integration assessment and code updating. Documentation and confirmed-decision summarization use Medium. Routing, CRUD, test execution, export and cleanup are Python operations without an independent model. Ponytail main/review guidance inherits the calling model. `market-analysis` and separate improvement stages are not shipped.

Global SQLite provider settings are the sole authority for High/Medium/Low model mappings. Configure them in Settings or the full provider CLI. Project AGENTS.md/CLAUDE.md model fields do not override those choices; their authored project instructions remain intact. Requests record logical potency, requested model and separate reasoning effort. Native dispatch passes the validated concrete choice, and unreported actual model identity remains unknown. Missing or retired mappings block model execution rather than silently choosing another model.

Built-in adapters translate both structured engine phases and readable conversations to the selected native client. Paid access is checked at public entry points and before model dispatch. Custom JSON command adapters remain an explicit extension, not subscription proof. See [provider connections](providers.md) for native capabilities and verification limits.
