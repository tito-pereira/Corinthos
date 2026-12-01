# Atlas spatial interface

## Goal and owner direction

Replace the existing Main/Project presentation with a monochrome, interactive isometric Atlas. Reuse the user's Downloads assets: New Logo.png, Central Tile.png, Open Slot.png and Project Tile.png (confirmed in this session). The supplied wordmark preserves its own lettering. Existing provider eligibility, isolated conversations, project operations, recovery, cancellation and Update remain functional.

The centre is level 1. Project rings are levels 2, 3 and 4, with 8, 16 and 24 cells, respectively, for 48 projects. Only the next ring becomes selectable when every cell of the previous ring is occupied. No destructive migration or deletion of existing projects is authorized. Existing excess projects must remain accessible and new admissions must respect capacity.

## Interaction and design contract

- An invisible square grid projects to isometric screen coordinates. No visible grid lines.
- Central Tile selects Main and its conversation. A project tile selects that project, exposes Idea List / Task List / Execute Task, and switches the docked conversation to that project.
- Available Open Slot selects a project creation/import chooser. The resulting project occupies that cell, retained across sessions independently of recent-project ordering.
- Left-click selects, left-drag pans without accidental activation, wheel-up/down zoom within bounds. Include keyboard selection, zoom and recenter controls.
- Definitions icon is bottom left; Definitions retains account/model settings and Update remains available. Chat remains at the bottom; transcript can expand without replacing the spatial identity.
- Only achromatic assets/tokens: porcelain, white, smoke, concrete, graphite and black. Display the original wordmark; body typography uses a rounded sans stack until a licensed font file is supplied.
- UI verification follows the owner's standing instruction to leave visual acceptance to them; functional interactions/builds are checked automatically. No provider live calls are needed.

## Implementation units

### Stable project locations

Own Python catalog/GUI onboarding and focused Python tests. Persist cell associations in global SQLite, list beyond the old ten-recents limit through a dedicated Atlas surface, preserve unavailable/existing projects, and enforce new-project capacity and requested-cell occupancy atomically with catalog ownership. Do not change provider admission or source/project storage layout.

### Spatial canvas

Own atlas model, canvas, component styles and focused interaction tests. Render supplied assets with CSS grayscale/blending (retain original bytes), progressive rings, pointer drag/zoom and keyboard controls. The common snapshot contract carries projects with atlas_slot:number|null, capacity, base and overflow visibility.

### Application integration

Own App.tsx, App.test.tsx, bridge.ts, root styles and ConversationView files. Reuse existing async-operation/state binding; replace sidebar/navigation with Atlas, central/project selection and docked chat. Retain list/execute/recovery/update dialogs and provider settings. Add typed Atlas bridge exposure and meaningful functional tests.

### Integration and delivery

Root verifies actual changes, runs relevant Python/frontend/native checks, reviews the integrated diff and keeps existing user WIP excluded. Document the new interaction/identity, save meaningful results in Brain and verify saved notes. Refresh the installed application if the verified build permits; report installation/CI/visual limits separately.

## Evidence

Tests cover ring boundaries (0, 7, 8, 23, 24 and 48 projects), stable slots, selected-slot creation/import, unavailable/overflow preservation, capacity/idempotent existing operations, pointer drag versus click, bounded wheel zoom, keyboard access, main/project conversation binding and action dialogs. Existing provider/ownership/cancellation tests remain authoritative and are updated only where the presentation contract changed.

## Out of scope

Agent-tree/performance graphics, new user-question/resume protocol, evaluator agents, scheduling changes, paid-provider policy changes and automatic per-merge updaters are not introduced by this spatial-project interface request.
