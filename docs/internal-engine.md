# Corinthos internal engine

This is the reusable Python/SQLite/LangGraph core and its manual engineering skills. A standalone copy contains the same maintained source and pinned guidance as the Corinthos repository. The desktop, Git history, provider configuration, credentials and project/runtime data are excluded.

## Install and start

Use Python 3.12 or newer. From this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\corinthos.exe engine --help
```

On POSIX, use `.venv/bin/python` and `.venv/bin/corinthos`. In the maintained repository, install `.[dev]` when development checks are needed. The separate manual distribution needs no Git repository. If its environment is already prepared, use the local console command directly.

The standalone console accepts `corinthos engine ...` and `corinthos-engine ...`. Its optional `run.ps1` helper calls the standalone CLI through the local environment; for example, `./run.ps1 status --root PROJECT`. The helper follows the machine's normal script policy.

## Project records

For the managed architecture, import an external repository or create a No Repo project, and keep the returned project root and identity:

```text
corinthos project import --repository REPOSITORY --description "Project purpose"
corinthos project list
corinthos project retry --project-id PROJECT_ID
corinthos project analyze --root MANAGED_PROJECT
```

The standalone distribution supports the same `project` commands. [Managed projects](managed-projects.md) describes catalog/storage ownership, retained failures, model mappings and CI. Logical skill defaults are supplied; global SQLite settings supply concrete models. Configure provider access and tiers through the installed application's Settings or full provider CLI before using project functions. A manual copy uses those same per-user settings and vendor-installed clients; provider state and credentials are not exported. See [provider setup](providers.md).

The earlier engine initialization remains available for existing directory-based workflows. Use absolute paths and keep the IDs returned by each command:

```text
corinthos engine init --root PROJECT
corinthos engine idea add --root PROJECT --title "Application improvement"
corinthos engine group add --root PROJECT --idea IDEA_ID --title "Independent group" --worktree WORKTREE
corinthos engine task add --root PROJECT --group GROUP_ID --title "Change the behavior" --description "Original goal and required behavior"
corinthos engine idea list --root PROJECT
corinthos engine group list --root PROJECT
corinthos engine task list --root PROJECT
corinthos engine decision add --root PROJECT --title "Technical choice" --description "Decision and rationale"
```

The idea -> group -> ordered task hierarchy has no additional step level. Groups use explicit working directories; parallel execution requires independent worktrees. SQLite owns mutable lists, task definitions, attempts and report histories. Project knowledge can remain in ordinary `context/PROJECT.md`, `context/ARCHITECTURE.md`, `context/CURRENT_STATE.md`, README and development guidance.

Legacy core state lives below `context_agents/corinthos/engine/`; managed projects use `agents/state/`. Keep its application database when backing up durable plans/history; generated Markdown files alone are not a complete restore. Checkpoints serve execution recovery, while graph artifacts are rebuildable derived context. Earlier numbered Markdown lists are not imported automatically.

## Use a skill manually

The `.agents/skills/` folder contains these maintained reasoning instructions:

```text
create-steps-list     create-feature       guide-feature
implement-feature    review-feature       code-updater
docs-updater         codemaster           validate-feature
```

For a task attempt:

```text
corinthos engine attempt --root PROJECT --task TASK_ID --instructions "Original task or focused correction"
corinthos engine context --root PROJECT --stage implement-feature --task TASK_ID --attempt ATTEMPT_ID
```

Give the resulting request context to the chosen assistant along with the selected skill. Read the loaded instructions and source references. Relevant stages load pinned Ponytail main guidance, load its full review guidance for review, and execute scoped Graphify actions before returning context. Ponytail's entrypoint is instruction activation rather than a terminal executable; Graphify commands are actual child processes. Failed required actions are explicit.

A bound Graphify query receipt with `status: no-matches` and exit4 records a completed search with zero hits. It does not by itself block the phase or prove the graph is empty. Supplied context includes a labelled bounded structural overview when retrieval misses; use it and targeted source evidence rather than inventing matched results. Real command failures, wrong/stale bindings and legitimate missing prerequisites remain blocking. The original query receipt/output is retained unchanged.

The context includes a `request_id`. Save the assistant's response as UTF-8 JSON:

```json
{
  "status": "success",
  "report": "What changed, the checks actually run, and remaining limitations."
}
```

Record it through the core and regenerate readable history views:

```text
corinthos engine result --root PROJECT --request REQUEST_ID --file RESPONSE.json
corinthos engine export --root PROJECT --task TASK_ID
```

Use `changes-needed` with nonempty `instructions` for a correction, or `blocked` when required work cannot proceed. Review workers report findings and do not edit the implementation. Implementation success is a phase result; independent review/guide routing establishes task acceptance. Original goals and acceptance criteria remain retained across attempts.

For decomposition, use `--stage create-steps-list --group GROUP_ID`. Project/group stages can omit task/attempt IDs. Planning context supplies the selected idea and up to 25 existing ordered tasks, with truncation/count fields; use `task list --group GROUP_ID` when the complete list is needed. Preserve complete histories through codemaster's integration assessment.

For group planning, use `context --stage add-group --idea IDEA_ID` against a managed project with a registered Git repository. The request includes that idea, bounded existing groups and a response schema. A successful response must contain `groups`, with 1 to 25 objects containing only a nonempty `title` of at most 16000 characters. Python creates separate managed worktrees and persists the groups when consuming the response. The same request/result can be retried without duplicating accepted groups; changed retained worktrees are preserved and refused. Read-only planning results are rejected if their source evidence became stale.

Only a successful `create-steps-list` response imports `tasks`. Supply at most 100 objects, each containing exactly `title`, `description` and `acceptance` as nonempty strings of at most 16000 characters. The entire UTF-8 JSON response must also fit within 2,000,000 bytes, including JSON encoding, all tasks, the report and every other field; the per-field/count limits do not override this total. Python appends them in order in the same transaction that consumes the request; replaying the same result creates no duplicates. Omit `tasks` when no additions are intended. For example:

```json
{"status":"success","report":"One ordered task","tasks":[{"title":"Add export","description":"Export the selected record","acceptance":"The selected record round-trips correctly"}]}
```

`findings` is optional JSON evidence retained with the response. The engine does not interpret it or change routing from it; review/guide routing uses `status`, and corrections use `instructions`. Planning edits are blocked while a run owns the project. A worker keeps the worktree admitted for its execution.

## Run through a command adapter

Managed projects can create a unique group branch/worktree and run the complete codemaster pipeline:

```text
corinthos engine add-group --root PROJECT --idea IDEA_ID --title "Independent change"
corinthos engine codemaster --root PROJECT --group GROUP_ID --provider codex
corinthos engine integrate --root PROJECT --group GROUP_ID --provider codex --local
```

The full pipeline plans empty groups, executes ordered tasks and serially tests/assesses exact candidates before publication. Repo Collaborator creates one PR per group and awaits its maintainer. Repo Owner retains `awaiting_authorization` candidates; inspect them with `corinthos engine integrations --root PROJECT`, then use `authorize-integrations --candidate CANDIDATE_ID` only with the user's explicit merge authorization. GitHub permissions/rules still apply. No Repo fast-forwards its owned actual local Git main to the tested candidate without GitHub. All modes preserve complete attempt histories and require paid provider access, model tiers and configured checks. `--local` validates without pushing or changing main, including No Repo.

The standalone distribution also includes `project trash`, `trashed`, `restore-inspect`, `restore --strategy maintain|update`, `purge --confirm` and `repository get|set|verify|connect`. See [managed project lifecycle and repository policy](managed-projects.md) before Update or permanent deletion. Archived groups/tasks stay in SQL history and are omitted from active CLI lists; `--include-archived` includes them explicitly.

Use `engine integrations --cursor NEXT_CURSOR` for later candidate pages. `engine reconcile-integrations --root PROJECT`, optionally restricted with repeated `--candidate ID`, verifies already requested GitHub merge outcomes without sending another merge. Archived candidate outcomes remain readable and cannot be authorized again.

For the task loop alone:

```text
corinthos engine run --root PROJECT --group GROUP_ID --provider codex
corinthos engine report --root PROJECT --run-id RUN_ID
corinthos engine report --root PROJECT --run-id RUN_ID --budget 100000
corinthos engine report --root PROJECT --run-id RUN_ID --full
corinthos engine cancel --root PROJECT --run-id RUN_ID
corinthos engine recover --root PROJECT --run-id RUN_ID
```

The adapter is a native argument vector executed without a shell in the bound worktree. It receives one JSON request on stdin and returns one JSON response on stdout. The request includes the stage, task/attempt context, loaded `instructions`, graph context, `action_receipts` and explicit response instructions. The response requires `status` and `report`; optional `instructions`, `findings`, `tasks` and scoped `usage` follow that contract. Check `engine run --help` for timeout and attempt-limit arguments.

Built-in native adapters translate this contract to Claude, Codex, Gemini and Grok, including concrete SQLite model choices and structured results. Native conversations use the Medium tier; reasoning skills use their declared potency. Public project/command entry points require current paid verification, and queued choices cannot silently change. The mutually exclusive `--command-json` extension remains available for explicitly configured custom adapters; it does not bypass the account policy. Controlled fixtures verify all four protocols; live acceptance remains Codex-only. No provider account or credentials are copied into this distribution.

When a provider actually exposes request-level usage, the response can include:

```json
{
  "usage": {
    "source": "reported",
    "scope": "call",
    "input_tokens": 100,
    "output_tokens": 40
  }
}
```

Report only available measurements and their real scope. Opaque providers remain unknown; estimates stay labelled and cumulative session summaries do not become per-call usage. Reports separate elapsed latency, work, waiting evidence, retries and own/inclusive usage. A token-budget percentage uses the supplied denominator and does not measure task completion. Collector health/coverage exposes incomplete observations without changing task outcomes.

The generic command adapter omits unverified provider `model` and `session_id` strings from telemetry. It hashes a reported call `request_id` for deduplication rather than retaining its raw text. Prompts, reports and credential-like arbitrary metadata do not enter telemetry through these fields.

Read-only desktop reports keep complete totals while bounding detail lists to fit the transport. `detail_counts` and `details_truncated` identify omitted detail; use the local CLI `--full` option for the complete operation history. `recover` acquires the engine ownership lock before marking abandoned observations interrupted; it refuses to interrupt a live execution. Checkpoints are retained separately, while pending-task reruns use a new execution. A generic checkpoint-resume CLI is not exposed.

## Refresh and scope

The deterministic command names `get-ideas`, `get-groups`, `add-group`, `rmv-group`, `add-decision` and `rmv-decision` are also available after `corinthos engine`, using the same arguments as their nested record operations. These commands query or transact SQLite without loading a model skill.

Graphify uses local code extraction by default, with semantic/model backends disabled for that path. Index identity includes source/worktree/content and tool configuration/version. Source edits trigger refresh; separate groups use isolated generations. Graph results help locate relationships and potential impact, while code inspection and required tests establish correctness.

README-only and empty repositories receive a source-fingerprint-bound inventory from Graphify's pinned classifier. Context explicitly records that no supported code and no extracted code graph exist, allowing initial planning and implementation. Adding code invalidates that inventory and requires real extraction; extraction errors on supported code remain failures.

Dynamic group admission, per-merge updater scheduling, Atlas/code visualization, hosted schedules and evaluator twins are outside this implementation. The retained Corinthos desktop is preserved for later core UI reuse. Offline fixture checks do not establish live Codex/Claude behavior or billing.

To create another clean copy from the maintained repository, run `python tools/export_internal_engine.py NEW_EMPTY_FOLDER`. The exporter refuses nonempty destinations, validates pinned guidance/license digests, copies curated code/resources and writes `EXPORT-MANIFEST.json` with file hashes. Refresh by creating a fresh copy; project data is backed up separately.

Corinthos code is MPL-2.0. Ponytail instructions retain MIT terms; Graphify retains Apache-2.0 and historical MIT notices. See `LICENSE`, `THIRD-PARTY.md` and `src/corinthos/resources/core_tooling/licenses/`.
