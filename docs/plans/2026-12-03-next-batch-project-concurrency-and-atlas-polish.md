---
date: 2026-12-03
status: queued
implementation: not-started
---

# Next batch: concurrent project operations and Atlas polish

## Goal and authority

The owner requested these items for the next implementation on 2026-12-03. Record and plan them now; do not start implementation in this planning turn. Keep the existing engine, provider admission, recoverable imports/restores, monochrome identity and owner-led visual acceptance.

## Requirements

- **R1 - Independent projects:** While one import runs in the background, the user can create, import and restore other projects. This applies to multiple operations of the same kind as well as mixed kinds. A long restore must also leave unrelated operations and Atlas refresh responsive.
- **R2 - Independent tracking:** Each pending request and accepted operation retains its own draft, target slot/project, progress, errors, retry and cancellation. One foreground dialog remains sufficient. Closing or reopening a view does not cancel, duplicate or select another job. Completion cannot overwrite a newer modal, busy state, project or chat scope.
- **R3 - Conflict safety:** Enforce same-project, reserved-slot, existing source-ownership, ring and 48-slot capacity rules in Python, not only disabled buttons. Failure/cancellation/interruption releases only the owning reservation. Preserve source/context data and recoverability; do not bypass the publication commit boundary.
- **R4 - Remove duplicate text:** Remove the visible canvas readout behind Your Workspace, including its duplicate heading and project count. Keep the panel's authoritative occupied/total slot count.
- **R5 - Logo window:** Put the existing Corinthos wordmark inside a compact window matching the established surface treatment. Preserve its Main-page click behavior, accessible name, original lettering and image proportions.
- **R6 - Dark-mode artwork exception:** Tiles, their architectural images and the Corinthos wordmark keep their original light-mode colours in dark mode. Other interface colours continue to follow the current reversed grayscale palette. This supersedes the earlier whole-interface inversion for these specific assets. Keep original source files unchanged; do not globally disable inversion for Settings/loading glyphs.
- **R7 - Remove zoom guidance:** Remove the visible Drag/Scroll/open-slots/levels phrases and their surface above the zoom bar. Retain appropriate nonvisual canvas/keyboard instructions and valid ARIA references.
- **R8 - Right-side zoom:** Move the existing zoom bar to the right, retaining zoom limits, readout, recentering and keyboard/pointer behavior. Reserve clearance from the conversation dock and from the Workspace/selected-project panel.
- **R9 - Bounded panel titles:** Shorten only the displayed project-panel title, with an initial engineering target of 32 graphemes including an ellipsis and at most two lines. Keep the full project name, existing storage/name-validation limits and accessible/hover text. A character limit alone is insufficient: cap panel height above the zoom bar and allow internal action scrolling on short/narrow windows. Do not truncate stored names, chat context or repository identities.
- **R10 - Chat label:** Show exactly `Main Chat` for Main, and only the selected project's name for Project. Add no quotation marks, `project chat` suffix or `Corinthos` prefix. Preserve conversation identity, provider binding and existing overflow handling.

## Grounded findings

- `apps/desktop/src/App.tsx` shares `creationId`, pending-import origin/start/failure state and form busy flags. Its Create form is disabled by another operation's `creationId`. Existing operation maps and per-operation origins are the pattern to extend.
- Ordinary import releases the catalog lock before analysis: `src/corinthos/projects.py:603,657`. Restore is different: `src/corinthos/lifecycle.py:141-152` holds `catalog.lock` across `_owned`'s yield, including remote checks, source staging/replacement and analysis in `restore`. Removing GUI flags alone will not provide full concurrency.
- `atlas_slots` currently represents final placements. Restore chooses a slot before slow work and inserts it at success; `_sync_atlas` removes placements for non-active projects. Releasing the long restore lock therefore needs durable, reservation-aware accounting rather than an unprotected early slot choice.
- `apps/desktop/src/AtlasCanvas.tsx` renders the duplicate readout and visible guidance. Its CSS places the toolbar on the left. `App.tsx` already measures composer clearance; reuse that flow for the new right-side safe area.
- Dark artwork currently uses shared inversion and screen blending in `palette.css`. The tile and wordmark PNGs have opaque white mattes. Simply removing inversion while retaining multiply on a dark background still changes their colours; normal compositing exposes rectangular mattes. The new implementation needs matte-aware, theme-independent artwork rendering.

## Implementation units

### U1. Catalog reservations and concurrency contract

Files: `src/corinthos/projects.py`, `src/corinthos/gui.py`, affected Atlas projections; tests in `tests/test_atlas_catalog.py` and new `tests/test_project_operation_concurrency.py`.

- Reuse the existing catalog SQLite and operation identities. Add the smallest durable reservation representation needed for pending/restoring placements; avoid a new database or general scheduler.
- Allocate/check reservations atomically under short catalog transactions. Include them in slot availability, capacity/ring calculations and Atlas snapshot revisions, without publishing an inactive restored project as ready.
- Make refresh/reconciliation preserve live reservations. Release/recover by matching ownership and actual terminal/dead-owner evidence, not an arbitrary elapsed-time threshold that can expire a slow live import.
- Retain bounded operation history, paid/account/executable/allowance checks and existing identity/path deduplication. Provider-side concurrency may still be limited; attach busy/quota failures to the affected job rather than globally locking project creation.

### U2. Restore lock scope and source ownership

Files: `src/corinthos/lifecycle.py`, `src/corinthos/projects.py`, relevant repository ownership helpers; tests in `tests/test_project_lifecycle.py`, `tests/test_gui_lifecycle.py` and the new concurrency test file.

- Split restore into short admission/reservation and finalization catalog sections, with remote inspection, downloads, source replacement and analysis outside the global catalog lock.
- Keep per-project/run ownership and exclusive ownership of a source-changing restore across its slow phase. Reject conflicting registration/import/relink or overlapping source use; revalidate identity, lifecycle, source and reservation ownership before final publication.
- Inventory `_owned` callers before changing it. Preserve Trash, purge and replacement recovery semantics, maintain consistent lock ordering, and never wait for slow project/provider work while holding the global catalog lock.
- Preserve Maintain/Update choices, stopped task/history rules, authored documentation and existing failure recovery. Cancellation after committing must report the actual outcome.

### U3. Per-request GUI state

Files: `apps/desktop/src/App.tsx`, `apps/desktop/src/ProjectManagement.tsx`, `apps/desktop/src/bridge.ts`, `apps/desktop/src/atlasModel.ts`, `apps/desktop/src/AtlasCanvas.tsx`; tests in `apps/desktop/src/App.test.tsx`, `apps/desktop/src/ProjectManagement.test.tsx` and new `apps/desktop/src/atlasModel.test.ts` where reservation-model coverage requires it.

- Extend existing operation records/origins instead of adding a second execution layer. Track pending requests separately until their real server operation ID arrives; never fabricate a backend operation.
- Bind each draft and error/retry/cancel/view action to its own job. Use only the currently viewed form's busy state to disable its submit controls. Single native folder-picker/dialog behavior can remain; background jobs must not own that global UI state.
- Consume reservation-aware Atlas state and indicate unavailable in-flight slots using existing assets/status treatment. Preserve per-job modal/scope ownership and prevent duplicate submissions or late completion takeover.

### U4. Atlas presentation and labels

Files: `apps/desktop/src/App.tsx`, `apps/desktop/src/AtlasCanvas.tsx`, `apps/desktop/src/ConversationView.tsx` if necessary, `apps/desktop/src/style.css`, `apps/desktop/src/AtlasCanvas.module.css`, `apps/desktop/src/ConversationView.module.css`, `apps/desktop/src/palette.css`, `.interface-design/system.md` and `docs/gui.md`; existing App, AtlasCanvas and ConversationView frontend tests.

- Delete the duplicate visible readout and unused styles. Replace visible guidance with nonvisual instructions where needed, preserving canvas accessibility.
- Reuse the shared compact surface for the logo. A neutral light artwork backing may remain inside that frame to preserve original black lettering in dark mode.
- Separate architectural/wordmark artwork treatment from UI glyph treatment. Resolve the opaque matte with existing geometry or separate non-destructive masks/transparent presentation; preserve original RGB content and source files, without redrawing the artwork. Verify that neither dark blending nor large white rectangular mattes undermine the intended result.
- Move the zoom controls right. Share composer/toolbar clearance with the right panel's maximum height, retain a clear gap, and constrain long displayed titles without changing underlying names. Preserve full title accessibility and scroll overflow within the action area.
- Apply the two exact chat-label forms without changing conversation keys or prompts.

U1 establishes the reservation/projection contract before U2/U3 integration. U4 can be prepared independently, but U3/U4 both touch App/Atlas files and must have one writer or run serially. Keep current unrelated WIP excluded.

## Verification contract for implementation

1. Pause A's import analysis at a deterministic barrier. Admit B Create, C Import and D Restore on different projects/slots before releasing A. Repeat with multiple imports/restores and finish them out of order.
2. Pause an Update Restore during remote staging and during analysis. Unrelated creation/import and Atlas refresh must complete their short work without waiting for that restore.
3. Reject same-project, same-reserved-slot, full/ring-locked and conflicting/overlapping source operations without disturbing unrelated jobs. Exercise refresh during reservation, cancel/failure/interruption/retry, and stale-owner release attempts.
4. Cover dismiss-before-start-response, multiple failed starts, independent retries, per-job cancel, reopen without redispatch, provider denial and completion while another modal/project/chat is active. Failures must stay attached to their own job.
5. Assert one visible Workspace count, no duplicate readout/guidance, unchanged logo Main action, exact chat labels and preserved accessible instructions.
6. Exercise very long/Unicode project titles, narrow/short supported windows and expanded composer geometry: right panels and zoom controls must not overlap. Keep full names intact and reachable.
7. Check original asset hashes and theme-independent tile/logo treatment in both modes, including hover/selection effects. Settings/loading glyphs and other UI colours still follow the dark palette. The owner performs visual acceptance.
8. Use disposable fixtures and controllable analysis/Git boundaries; do not run expensive live provider calls merely to prove concurrency. Run affected backend/frontend suites and production/native checks during implementation, followed by the normal local delivery path.

## Planning boundary

This document queues the implementation. No production code, runtime state, project data, artwork, dependency, installed application or provider account is changed by this planning update. Exact reservation schema, lock-order integration and matte-mask details require implementation-time inspection and focused proof; the required user-visible behavior above is settled.
