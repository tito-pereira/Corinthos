# Desktop guide

Corinthos uses Atlas as its desktop identity: a white and grayscale isometric world built from the supplied Central Tile, Project Tile, Open Slot and wordmark artwork. The central temple selects Main, while a project tile selects that project's actions and conversation. The bottom conversation dock has one centered heading, `Main Corinthos chat` or `"X" project chat`, on the provider row, with the transcript toggle at the right. Settings is the bottom-left icon; it contains blank Language, an inert Dark Mode switch and Providers. Update is stacked above Settings, aligned beside the composer. The Settings page has a centered title and omits the Update/Settings/version cluster; Back restores Atlas and its controls.

## Explore Atlas

Left-click a tile to select it. Left-click and drag to pan; a drag does not activate a tile. Scroll up/down to zoom within bounds, or use the unchanged zoom/recenter controls on the left. Four lines above them show drag guidance, scrolling guidance, available slots and current level. These controls stay above the provider row when the message input grows. The canvas also accepts arrow keys, plus/minus and Home while focused, and tiles retain normal keyboard button activation. Tiles align on a common isometric lattice without captions below them; hover and accessible descriptions retain their names and status.

The centre is level 1. The next three rings contain 8, 16 and 24 project cells, giving 48 project slots through level 4. Only when the current ring is full do the next ring's Open Slots appear. Clicking an Open Slot offers Create Project and Import Project; creation/import retains that selected position. A tile's position is stored in global SQLite and does not change with recent-project ordering. Unavailable projects keep their occupied positions; existing excess projects remain accessible in the project directory with no assigned cell. New managed creation/import respects capacity. Retained legacy `project init` remains a compatibility interface.

## Provider and conversations

Select Claude, Codex, Gemini or Grok in Settings and connect through its native client. No provider is preselected on first launch; a successful connection becomes the remembered preference. Discovery normally requires no path entry, with Select Path as a fallback. High/Medium/Low dropdowns persist validated global SQLite choices; project Markdown cannot override them. Account verification, model availability and reported allowance remain separate. See [provider setup and access policy](providers.md).

New project access requires current paid verification. Signed-out, free, unknown and expired states disable project controls while keeping Settings, Update and owned status/cancellation accessible. Connection jobs are asynchronous, survive navigation and can be restored after reconnect. Provider/account/model changes cannot retarget already-admitted work. Usage bars show supported reported windows; unavailable usage stays unavailable.

Main uses its own neutral application scope and never silently targets a remembered project. Project conversation loads that workspace's README, instructions, canonical context, bounded supporting agent context and local skill paths. Missing/unreadable or omitted context is reported. Switching projects preserves pending work and late output in the original conversation.

Requests are asynchronous and cancellable. Output is bounded to 1 MiB; runs default to one hour. The recent transcript is bounded, with truncation/omission notices and original run artifacts retained until explicit discard. The shared runtime admits at most 64 retained runs per workspace, including the neutral Main workspace; its existing CLI can inspect/discard artifacts after a retained summary. Project run cards expose Apply Changes, Discard and Cancel directly.

Drag the small message-input grip beside Send upward to expand the input upward, or downward to shrink it. Its height stays between42 and120pixels. Focus the grip and use Up/Down, Home or End for keyboard resizing. Narrow windows reserve space beside the composer for Update and Settings.

## Projects

Create Project retains name and description fields, with optional repository-folder selection. After paid-account verification, it calls the shared deterministic Python operation without a model call. Managed context/testing/state live in the application's data area, while the selected repository remains external. Missing fields, unsafe paths and identity conflicts are reported. Creation preserves existing contents and can prepare a project before its repository is selected.

Atlas's project directory includes all known managed and registered legacy projects, with unavailable entries distinct from valid ones. The desktop collects bounded metadata pages from one catalog revision and restarts if membership or placement changes during loading; the old ten-recents API remains a compatibility surface. Directory descriptions are bounded previews, while opening a project retains its full description. Choose Other and Import use the owned local Windows folder browser. Selecting an inner source directory resolves its enclosing Corinthos workspace, retaining that workspace's instructions and skills.

Import selects an external repository and opens a description form. Python registers its path, preserves the description in PROJECT.md and performs graph-first technical analysis. The connected native provider can complement structural findings; static import executes no repository scripts and makes no source copy. Incomplete imports remain visible with Retry and controlled Discard; retry keeps the identity/progress, and a failed re-import retains the last good project. Authored context is preserved and generated changes become proposals when needed. See [managed projects](managed-projects.md).

Resume recognizes both managed folders and registered repository folders, including inner source paths. Older compatible workspaces retain their existing execution path until explicit migration; they are not silently converted from Markdown lists into SQL records.

## Ideas, tasks and project changes

Idea List opens a list of the project's decisions, corresponding to DECISIONS.md. Task List opens its implementation groups, corresponding to the older implementation-group Markdown view. Managed projects read authoritative SQLite records; retained authored decision text remains available as supporting context. Both windows show exactly `Nothing Yet` when empty. Bounded pages expose Load more so later records remain reachable. Access errors remain errors. Opening lists, recents or group selection never dispatches a provider.

Execute Task opens a project-bound group selector after paid access is verified. Select one or several groups, loading later pages where necessary, then start the managed codemaster pipeline explicitly. Empty selection content shows `Nothing Yet`. Execution also needs a valid native model, allowance, checks and publication capabilities. Python runs independent groups, validates without merging in workers, then assesses and integrates exact candidates serially. Engine run cards expose cancellation/status and retain SQL histories; they do not offer legacy Apply/Discard over codemaster-owned integration.

Conversation and retained legacy task cards keep the original project/run after navigation. Apply Changes uses existing scope/fingerprint checks and shows applied paths/count or a conflict. Managed conversation output maps back to the registered external repository; its temporary state remains under agents/. Discard retains the supplied outcome summary before deleting isolated artifacts; conversation text remains. Cancel stays pending until ownership/process cleanup is confirmed. A conflict never offers a force overwrite or claims success.

## Installation and evidence

The reference branding is packaged with the desktop; no Pictures path or external fonts are required. Native folder-browser internals follow OS rendering, while application controls and overlays use black, white and grayscale. Update uses the installed application's signed staging/recovery flow, separate from project `code-updater`.

Use disposable fixtures outside every existing Corinthos workspace ancestor for native/raw-import verification, with separate user-state/WebView/temp paths. The installed-wheel peer and actual native binary must match the feature being observed. Shipping health, mocked UI behavior, controlled provider processes, real desktop observations and live AI-provider behavior are different evidence; do not infer one from another.
