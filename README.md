# Corinthos

Corinthos is a local Python application with a reusable LangGraph workflow core, SQLite project memory, Ponytail engineering guidance, Graphify code retrieval and passive usage/timing reports. One installation serves multiple independent projects.

The repository retains the existing two-page desktop, project-workspace operations and installed-app Update for reuse. The internal core has its own explicit CLI and data namespace. Legacy `.corinthos` and `.nukytera` project state is preserved; no automatic migration is supplied.

## Start from source

Python 3.12 or newer is required. From the repository:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m corinthos --help
```

On POSIX, use `.venv/bin/python` for the last two commands. Continue with the virtual environment's Python and console command (`.venv/Scripts/corinthos.exe` on Windows or `.venv/bin/corinthos` on POSIX), or activate that environment first. Source commands do not install or replace the desktop app. The Windows shared installer remains `install.ps1`; see [installation and Update](docs/updater.md).

```text
corinthos project init --root <absolute-project-path>
corinthos project open --root <absolute-project-path>
corinthos skill list --root <absolute-project-path>
```

For the managed layout, use `corinthos project create` or `corinthos project import`. Python provisions a cataloged project and registers an external repository without copying it. Five fixed context documents, project testing definitions and separate application/checkpoint databases live in the Corinthos data area. Failed imports retain resumable state; re-import preserves authored context and last-good content. See [managed projects, analysis, model selection and CI](docs/managed-projects.md).

The retained `project init` interface fills missing legacy blueprint content, including the 21 target skills. Existing repository content, context, custom instructions and customized skills remain intact. Older `context_agents/corinthos/` workspaces remain explicit compatibility inputs; `project migrate` preserves their database histories in the managed layout.

## Use the internal core

```text
corinthos engine init --root <absolute-project-path>
corinthos engine idea add --root <project> --title "Improve the application"
corinthos engine group add --root <project> --idea <idea-id> --title "Independent work" --worktree <working-directory>
corinthos engine task add --root <project> --group <group-id> --title "Implement the change" --description "Goal and required behavior"
corinthos engine run --root <project> --group <group-id> --command-json '["/absolute/provider","argument"]'
corinthos engine report --root <project> --run-id <run-id>
```

The core executes ordered tasks through the shared implementation/review/guide attempt loop. Python owns state transitions; SQLite retains original goals, attempt instructions and report histories. LangGraph checkpoints live separately from application records. Parallel groups require independent working directories.

Relevant skills and workflows explicitly load pinned Ponytail instruction bodies and run scoped Graphify commands before provider dispatch. Code-only graphs identify their source worktree/content generation. Generated Markdown exports and graph artifacts can be recreated from their authoritative sources.

The command adapter accepts one JSON request on stdin and returns a JSON report on stdout. Existing arbitrary Codex/Claude command configurations may need an adapter to this contract. Controlled real-process fixtures verify the loop and synthetic usage accounting; live provider behavior and billing are not established by those fixtures. See [manual core use and provider contract](docs/internal-engine.md).

Passive reports distinguish reported, estimated and unavailable usage, operation timing, retries and waiting evidence. Telemetry does not decide task outcomes. Dynamic group admission, per-merge updater scheduling, hosted schedules, Atlas and default evaluator twins remain outside this implementation.

For a separate copy containing only the engine and manual skills, run `python tools/export_internal_engine.py <new-empty-folder>` from the maintained repository. The exporter excludes the GUI, `.git`, developer environments and project/runtime data, and retains license notices and file hashes. See [third-party attribution](docs/third-party.md).

## Retained workspace skill execution

Configure a native executable and its arguments as a JSON array. The executable receives a UTF-8 prompt on stdin, runs without a shell and must implement the selected skill. Choose arguments supported by your installed provider. Live Codex/Claude behavior has not been verified for this redesign.

```text
corinthos provider configure local --command-json '["/absolute/provider","argument"]'
corinthos skill run implement-feature --root <project> --group 1 --provider local --claim repo/src --claim task/task_1/implement-report.md
corinthos run list --root <project>
corinthos run get --root <project> <run-id>
corinthos run cancel --root <project> <run-id>
corinthos run integrate --root <project> <run-id>
```

Use your shell's quoting rules for the JSON array. Workers survive a CLI or desktop connection closing and hold the installed-runtime lease until their process trees are reaped. Inspect status/output and cancel explicitly. Independent claims can execute concurrently; overlapping active claims are rejected. Each run receives an isolated workspace. Integration checks all changed paths against its write scopes and original destination fingerprints before copying changes. Exit zero records process success; independent review and product acceptance remain distinct.

Snapshot preparation runs asynchronously; inspect the admitted run for preparation failures. Git-backed source must be clean before isolation; commit or separately preserve changes first. Provider processes are trusted local tools: isolation and ownership checks are coordination, not an operating-system security sandbox. Snapshots omit generated caches and are bounded to 10000 files/128 MiB. Output is bounded to 1 MiB and runs default to one hour. At most 64 retained runs per project are admitted; after retaining results, use `run discard --summary <outcome>` to remove terminal run artifacts.

## Continuity and cleanup

```text
corinthos continuity save --root <project> --pending "Next task" --verification "Relevant checks and limits" --resume "Where to continue"
corinthos cleanup reports --root <project> --group 1 --summary "Completed work and remaining limits"
corinthos cleanup group --root <project> --group 1 --summary "Group result and resume information"
corinthos cleanup planning --root <project> --summary "Documentation result and remaining decisions"
```

Cleanup saves the summary before removing temporary artifacts, preserves pending/blocker/resume fields and refuses active workers. Planning cleanup preserves `DECISIONS.md` by default; `--resolved-decisions` clears it only when the caller has consolidated all resolved and unrelated pending decisions. Bundled cleanup skills use this boundary. Direct external deletion is outside this guarantee.

## Desktop and verification

The Windows desktop has two pages: Main and Project. Main conversation is independent of remembered projects; Project conversation uses its workspace instructions, context and local skills. The left sidebar provides project creation/resumption/import or project ideas/tasks/execution, with Update anchored in its footer. The locally packaged temple/wordmark reference supplies the navy, silver, gold and cyan identity. See the [GUI guide](docs/gui.md).

Managed creation uses the shared deterministic Python operation. Import registers the selected external repository, preserves the description and performs graph-first analysis. Idea List shows decisions, Task List shows implementation groups, and Execute Task selects groups for codemaster; empty views show `Nothing Yet`. Resume retains recent projects and Choose Other. Project conversation results keep their scoped Apply/Discard/Cancel behavior. See [backend operations](docs/backend.md), [managed projects](docs/managed-projects.md) and [architecture](docs/architecture.md).

```text
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

Tests cover disposable workspace preservation, controlled real worker overlap/conflicts, core task attempts, actual pinned Graphify fixture commands, guidance delivery, scoped usage accounting and retained Update safeguards. Controlled providers do not establish live AI-provider correctness. CI also checks installed resources and the native bridge. The retained desktop interactions continue through their existing workspace API; the core/report interface is available for later UI integration. No release publication or real user-project migration is part of this snapshot.

Corinthos is licensed under [MPL-2.0](LICENSE). Bundled guidance and tooling retain their [upstream licenses](docs/third-party.md).
