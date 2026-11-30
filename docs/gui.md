# Desktop guide

Corinthos has two primary pages. Main shows `Welcome to Corinthos`; Project shows `This is the X project page` using its actual name. Dialogs, recent projects and the owned local folder browser are temporary overlays. Update remains available in the left-sidebar footer on either page.

## Provider and conversations

Select an available configured provider in the composer. Configure provider opens a temporary dialog for a name and native executable/argument JSON array, reusing the existing registry. The executable must accept a UTF-8 prompt on stdin and return readable text; its own ordinary configuration supplies authentication. Windows shell wrappers are refused. Missing or failed providers are reported; product replies are never canned. Controlled-process tests do not establish live Codex/Claude behavior.

Main uses its own neutral application scope and never silently targets a remembered project. Project conversation loads that workspace's README, instructions, canonical context, bounded supporting agent context and local skill paths. Missing/unreadable or omitted context is reported. Switching projects preserves pending work and late output in the original conversation.

Requests are asynchronous and cancellable. Output is bounded to 1 MiB; runs default to one hour. The recent transcript is bounded, with truncation/omission notices and original run artifacts retained until explicit discard. The shared runtime admits at most 64 retained runs per workspace, including the neutral Main workspace; its existing CLI can inspect/discard artifacts after a retained summary. Project run cards expose Apply Changes, Discard and Cancel directly.

## Projects

Create Project retains name and description fields, with optional repository-folder selection. It calls the shared deterministic Python operation and needs no provider. Managed context/testing/state live in the application's data area, while the selected repository remains external. Missing fields, unsafe paths and identity conflicts are reported. Creation preserves existing contents and can prepare a project before its repository is selected.

Resume displays at most ten recent entries and always offers `...` / `Choose Other`. Unavailable hints are distinct from valid projects. Choose Other and Import use the owned local Windows folder browser. Selecting an inner source directory resolves its enclosing Corinthos workspace, retaining that workspace's instructions and skills.

Import selects an external repository and opens a description form. Python registers its path, preserves the description in PROJECT.md and performs graph-first technical analysis. A configured JSON provider can complement structural findings; static import executes no repository scripts and makes no source copy. Incomplete imports remain visible with Retry and controlled Discard; retry keeps the identity/progress, and a failed re-import retains the last good project. Authored context is preserved and generated changes become proposals when needed. See [managed projects](managed-projects.md).

Resume recognizes both managed folders and registered repository folders, including inner source paths. Older compatible workspaces retain their existing execution path until explicit migration; they are not silently converted from Markdown lists into SQL records.

## Ideas, tasks and project changes

Idea List opens a list of the project's decisions, corresponding to DECISIONS.md. Task List opens its implementation groups, corresponding to the older implementation-group Markdown view. Managed projects read authoritative SQLite records; retained authored decision text remains available as supporting context. Both windows show exactly `Nothing Yet` when empty. Bounded pages expose Load more so later records remain reachable. Access errors remain errors. Opening lists, recents or group selection never dispatches a provider.

Execute Task opens a project-bound group selector. Select one or several groups, loading later pages where necessary, then start the managed codemaster pipeline explicitly. Empty selection content shows `Nothing Yet`. Selection itself needs no provider; execution needs a configured JSON adapter, checks and publication capabilities. Python runs independent groups, validates without merging in workers, then assesses and integrates exact candidates serially. Engine run cards expose cancellation/status and retain SQL histories; they do not offer legacy Apply/Discard over codemaster-owned integration.

Conversation and retained legacy task cards keep the original project/run after navigation. Apply Changes uses existing scope/fingerprint checks and shows applied paths/count or a conflict. Managed conversation output maps back to the registered external repository; its temporary state remains under agents/. Discard retains the supplied outcome summary before deleting isolated artifacts; conversation text remains. Cancel stays pending until ownership/process cleanup is confirmed. A conflict never offers a force overwrite or claims success.

## Installation and evidence

The reference branding is packaged with the desktop; no Pictures path or external fonts are required. Native folder-browser internals follow OS rendering, while application controls/overlays share the navy/silver/gold/cyan theme. Update uses the installed application's signed staging/recovery flow, separate from project `code-updater`.

Use disposable fixtures outside every existing Corinthos workspace ancestor for native/raw-import verification, with separate user-state/WebView/temp paths. The installed-wheel peer and actual native binary must match the feature being observed. Shipping health, mocked UI behavior, controlled provider processes, real desktop observations and live AI-provider behavior are different evidence; do not infer one from another.
