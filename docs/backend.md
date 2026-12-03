# Replacement backend operations

All project calls require an explicit `root`. Skill runs accept optional positive `group`, provider name or explicit command vector, `instruction`, relative `claims` and timeout. CLI help gives exact argument syntax. Protocol 2 uses bounded JSON-RPC 2.0 JSON Lines; handshake is required, mutations require request IDs and unknown/removed methods return method-not-found.

## Internal core and read-only reports

The `corinthos engine` CLI operates on the internal SQLite/LangGraph core. It initializes core state explicitly, manages idea/group/task/decision records, prepares manual worker context, records validated results, regenerates history views and runs the shared attempt loop. See the [command and provider guide](internal-engine.md). It does not silently import retained numbered Markdown task lists.

| RPC method | Parameters | Result |
| --- | --- | --- |
| `engine.status` | `root` | Core initialization/project status |
| `engine.report` | `root`, `run_id`; optional `budget` | Scoped operation/usage report with health and coverage |

Both report consumers use the same Python query implementation. The native method allowlist and typed bridge admit these read-only methods without dispatching a provider. Managed GUI execution now calls the selected-group codemaster pipeline; conversation and legacy workspace interactions retain their scoped operation lifecycle.

Usage is nullable when unavailable. Per-call reported and estimated amounts remain separate, while run/session summaries keep their declared scope. A budget percentage requires a positive supplied denominator and is unrelated to completion or solution quality. Telemetry excludes prompts, completions, raw tool/provider payloads and environment values. Action receipts and task reports remain separate local operational records.

## Retained workspace operations

| RPC method | Parameters | Result |
| --- | --- | --- |
| `system.handshake` | `protocol_version` | Version and advertised methods |
| `system.version`, `system.diagnostics` | none | Package/runtime and workspace format |
| `system.shutdown` | none | Closes peer; detached workers remain accounted for |
| `project.init`, `project.open`, `project.status` | `root` | Root, project UUID, workspace format |
| `projects.list` | none | Recent project navigation hints |
| `providers.status` | optional `root` | Configured explicit command vectors |
| `provider.configure` | `provider`, `command` array | Saved provider choices |
| `skill.list`, `skill.show` | `root`; `name` for show | Local skills/instructions |
| `skill.run` | `root`, `skill`; optional provider/command/group/instruction/claims/timeout | Run identity and initial status |
| `run.get`, `run.cancel`, `run.integrate` | `root`, `run_id` | Status or integration paths |
| `run.list` | `root` | Project-bound run records |
| `run.discard` | `root`, `run_id`, `summary` | Retains summary before removing terminal artifacts |
| `continuity.show`, `continuity.save` | `root`; supplied current fields for save | Bounded current context |
| `cleanup` | `root`, `kind`, `summary`; `group` for reports/group, optional `resolved_decisions` | Preserved continuity and cleanup result |
| `update.check`, `update.start`, `update.status`, `update.finish` | Existing operation ID/restart fields | Retained installed-app Update projection |

Runs observe `STARTING`, `RUNNING`, `SUCCEEDED`, `FAILED`, `CANCELLED` or `INTERRUPTED`. Status includes isolated workspace/output paths, original project/group, declared claims and error. On reconnect, owner locks distinguish live workers from interrupted records; a PID is not authority. Use explicit cancellation and wait for terminal state before cleanup/discard.

Health mode exposes only handshake/version/shutdown and bypasses ordinary project/provider/runtime construction. Protocol 1 retains only the core method names; replacement project result shapes are not the deleted Engine schemas. The GUI binds only the advertised replacement operations; removed Engine result schemas are not reused.

The native `workspace_request` allowlist admits the replacement operations and rejects removed Engine names. `update.finish` remains available only through its separate origin-checked native handoff. Main, Project and Settings use the `gui.*` interactions below and the retained Update operations.

## Native provider settings

`gui.providers.get` returns provider discovery, preferred/selected identity, connection generation, independent account/project/dispatch permissions, available models, SQLite tiers and reported usage windows. `gui.provider.connect` and `gui.provider.refresh` return owned asynchronous operations; use existing operation status/cancel calls. `gui.provider.disconnect` is local, and `gui.provider.models.set` validates model/effort against the current catalog and connection generation. An optional active operation ID restores pending sign-in after reconnect.

The shared Python admission policy covers public GUI, CLI, RPC and raw-command entry points. Native model work rechecks account freshness, allowance and captured provider/model binding before dispatch. Ordinary account refresh preserves unchanged connection identity; known authentication changes and failures invalidate proof. Health/version, Settings, Update and already-owned status/cancellation remain available while projects are locked. See [provider policy](providers.md).


## Desktop interactions

Managed `gui.create` accepts name/description and optional repository, with provider retained only as a compatible optional argument. `gui.import` accepts path/description/provider or a project-bound retry/discard action. Both creation and import accept optional `atlas_slot` to retain the selected cell; Python validates capacity, ring availability and ownership under the catalog lock. `gui.summary` accepts an optional nonnegative cursor and returns bounded items/groups, next_cursor and truncation state. `gui.execute` accepts explicit group_ids bound to the selected project. Empty list/selection results use Nothing Yet. These extend the existing native method names rather than exposing an alternate transport. Engine run references carry engine=true so clients do not offer legacy Apply/Discard over retained SQL histories.

Import operation projections expose optional `progress_percent` alongside phase/status. It is an integer from0to100 representing completed stage milestones, not elapsed time, token allowance or remaining duration. New imports retain monotonic progress; only the terminal successful operation reports100. Failure/cancellation retain the last value, and older operation records can omit the field. Dialog dismissal does not cancel an import; the existing operation identity, polling and explicit cancellation remain authoritative.

Cancellation and the start of publication share the operation lock. Once publication starts, cancellation stays closed through final registration so a committed project cannot be reported as cancelled. Genuine publication failures still retain their actual failed result.

`gui.atlas` returns every known managed or registered legacy project through bounded pages, independently of the ten-entry `gui.projects` compatibility view. Its optional `cursor` is a nonnegative integer. The first page returns `revision`, `next_cursor`, `total`, `base`, `capacity` and `projects`; subsequent requests include the returned revision. A catalog membership or placement change returns `changed: true` with an empty project page. The desktop restarts collection, accepting only a complete consistent result, with three total attempts before reporting a retryable error. Each page stays within 48,000 serialized bytes. Descriptions are previews of at most 512 characters with `description_truncated`; the full stored description remains available through project opening. Damaged or unavailable project databases remain individual unavailable entries rather than preventing the complete directory from loading.

GUI operations return `{ok: true, value: ...}` or a bounded `{ok: false, error: ...}` result so application read/conflict failures remain actionable without exposing transport internals. Mutations still require JSON-RPC request IDs. Native admission lists every supported name explicitly.

| Operations | Purpose |
| --- | --- |
| `gui.atlas` | Paid-access-gated, revision-bound pages of all known projects and durable Atlas placements. |
| `gui.projects`, `gui.open`, `gui.import`, `gui.create` | Validated recent hints, enclosing-workspace selection, preserving working-copy import and actual skill-backed creation. |
| `gui.operation.get`, `gui.operation.cancel` | Observe/cancel an opaque, scoped asynchronous request. Copy, provider, integration and publication work stays outside request handling. |
| `gui.conversation.open/get/send/output` | Main or project scope, bounded transcript, real provider admission and cursor-based output chunks. |
| `gui.summary`, `gui.execute` | Fresh read-only ideas/tasks; explicit local orchestrator dispatch or `No Tasks Yet`, including active-run deduplication. |
| `gui.idea.add` | Original-project-bound idea creation in authoritative SQLite; title and optional description. |
| `gui.trash`, `gui.lifecycle` | Bounded retained-project list; asynchronous identity inspection, Trash, Restore and owned permanent deletion. |
| `gui.repository.get/action` | Stored mode/source and verified GitHub capabilities; asynchronous policy configuration, connection and verification. |
| `gui.integrations.get/authorize` | Safe tested-candidate summaries and explicit selected-candidate Owner merge authorization. |
| `gui.integrations.reconcile` | Asynchronous verification of previously requested merges, without another merge request. |
| `gui.runs`, `gui.run.get/action` | Origin-bound retained runs and existing Apply/Discard/Cancel operations. Status reads fail promptly when integration owns the project lock. |
| `gui.provider.configure` | Legacy explicit executable/argument extension; it does not establish paid-account proof. |

Project references carry validated UUID/root metadata; conversations and run actions retain their originating scope across navigation. GUI replies and output chunks remain below the 65,536-byte transport frame. Scope validation never accepts an arbitrary output file path from the WebView. See the [GUI guide](gui.md) for behavior and limits.

Managed create/import also accept `repository_mode`. Lifecycle actions resolve retained project IDs against the catalog and exclude only their own operation when checking project quiescence. Trashed projects are excluded from normal active admission. Failed analysis after a successful source update returns retained-project state without an active project selection; inspection exposes the persistent incomplete status for Retry Update. Archived groups stay out of active summaries and execution selection. Repository modes and remote integration outcomes are independent of AI-provider connection/admission.
