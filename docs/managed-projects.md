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
```

The catalog owns project IDs and managed-folder locations. Per-project application SQLite owns the authoritative repository path, ideas, groups, decisions, tasks, attempts, reports and telemetry. LangGraph checkpoints are separate. Source repositories stay at their selected external paths; neither import nor uninstall copies or deletes them. Additional artifacts and proposed context updates belong under `agents/`, never new context filenames.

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

Creation is deterministic Python and can prepare a project before a repository is selected. Public project operations require paid-account verification. Import validates/registers an existing repository and performs static technical analysis. Add `--provider NAME` to import, retry or analyze to use a connected native provider; without one, the report explicitly contains Graphify structural findings without model inference. No repository scripts, dependency installers, tests, builds or source changes run during static import.

The user description remains in PROJECT.md. Generated architecture/current-state/analysis updates preserve authored content; changed documents become retained proposals rather than overwrites. Failed first imports retain their identity, description, progress and error for Retry. Failed re-import preserves the last good project and context. Discard removes only explicitly owned incomplete material and retains authored/unexpected content. Interrupted publication is journaled and recovered before retry.

Explicit migration backs up the older application/checkpoint databases into the managed layout, retains immutable histories and original source, and interrupts stale copied worker requests. It does not silently execute or delete the old project. Relink is the explicit operation for a moved repository.

## Technical analysis

`analyze-project` is the internal High-potency analysis skill. Graphify reuses a valid source generation or rebuilds stale/missing code structure; targeted source reads can supplement graph evidence. The report records project/repository identity, source revision and content fingerprint, graph generation, relevant input fingerprint, timestamp and requested/reported model where available. ANALYSIS.md is the current readable view, with reusable history in application SQLite. Technical output does not establish undocumented business intent or prove tests passed.

When Graphify's pinned classifier finds no supported code, import records a verified no-code inventory rather than claiming successful code extraction. Initial planning can use the owner's context; adding code triggers real extraction. Analysis activity is kept separate from Codemaster execution history.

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

Global SQLite provider settings are the sole authority for High/Medium/Low model mappings. Configure them in Definitions or the full provider CLI. Project AGENTS.md/CLAUDE.md model fields do not override those choices; their authored project instructions remain intact. Requests record logical potency, requested model and separate reasoning effort. Native dispatch passes the validated concrete choice, and unreported actual model identity remains unknown. Missing or retired mappings block model execution rather than silently choosing another model.

Built-in adapters translate both structured engine phases and readable conversations to the selected native client. Paid access is checked at public entry points and before model dispatch. Custom JSON command adapters remain an explicit extension, not subscription proof. See [provider connections](providers.md) for native capabilities and verification limits.
