---
date: 2026-12-03
status: ready
execution: code
---

# Import feedback, background operation and Atlas controls

## Goal Capsule

Make retained imports succeed when Graphify returns a valid empty search, expose useful progress while importing, allow dismissal without cancellation, and apply the supplied monochrome controls consistently with the existing Your Workspace panel.

## Planning Contract

The owner first requested the query correction and these interface requirements as next-batch plans, then explicitly authorized proceeding with all implementations after planning on2026-12-03. This is the current execution authority for both this plan and [the query-outcome outline](2026-12-03-queued-import-query-outcomes.md); the earlier planning-only notices preserve prior chronology. Preserve the existing Interface Design system, Ponytail/Graphify integration, logo/type, achromatic palette and owner-led visual acceptance. No new hosting, service or dependency is required.

## Requirements

- **R1 - Query outcome semantics:** Implement the linked correction across shared agent-facing guidance and affected skills. A verified no-matches/exit4 query is a completed search; provide bounded useful structural context or targeted fallback when initial retrieval misses. Preserve genuine blockers, exact receipt/binding/generation/freshness checks and retained-project Retry.
- **R2 - Import progress:** At the bottom of the import dialog, retain the phase text and add a numerical percentage next to a small black/white loading-circle image rotating clockwise. Percentage is stage-based estimated completion driven by actual backend milestones, not an elapsed-time animation. Keep it bounded/nondecreasing for a run, hold during unknown-duration analysis, and show100only when publication/registration finishes successfully. Failure/cancellation stops rotation and retains honest state. Respect reduced motion without losing numeric/text status.
- **R3 - Background dismissal:** Allow the import dialog to close while its existing asynchronous operation continues. Separate Close/Continue in background from explicit Cancel import. Handle both a registered active operation and closing before the start RPC returns. Continue tracking the original operation, provide a discoverable progress/reopen path, retain completion/error/retry/cancel access, and prevent hidden completion from hijacking a newer modal, selected project or chat. Reopening must not start another import. This concerns the import dialog in the existing application/session lifecycle.
- **R4 - Settings image:** Replace the current Settings symbol with the owner's supplied Settings Icon image, preserving button identity, label, keyboard/focus behavior and placement. Preserve original image bytes and use the existing achromatic asset treatment.
- **R5 - Small panels:** Reuse the visual surface treatment of the existing Your Workspace panel for Update, the current chat provider, the current Main/project chat-scope label, Show/Hide conversation, and the four Drag/Scroll/slots/levels guidance phrases. Each control/label gets an appropriately sized compact surface; the four guidance lines share one grouped surface. Reuse border/radius/shadow/typography treatment without copying the Workspace panel's absolute position or fixed width. Preserve existing labels, visibility, alignment, zoom/pan/chat behavior and Settings-page footer rules.
- **R6 - Delivery and preservation:** Keep authored project content, source repositories, fixed context filenames, unrelated WIP and protected installation guards. Verify packaged instructions/assets and update the local installed app/manual engine through their existing supported delivery paths. Keep documentation and Brain evidence current. The owner performs visual acceptance.

## Supplied references

The owner supplied Loading circle and Settings Icon with this request. Byte-identical planning references are retained in Brain under `wiki/projects/Corinthos/Architecture/assets/import-controls/`; the implementation uses those original bytes for frontend assets. Both images are1254x1254. Loading SHA256:21655a95a309ab0b015df3d3f314f4d4d7e6c74b34a754a6b30740fd0557d194. Settings SHA256:f592885645380da15b8bc5dc69dedd7ede5169a0da0f31ab0b9c6c9c1a96d2f9.

## Implementation Units

### U1. Usable analysis context

Own shared graph-context/receipt semantics, bounded fallback, affected skills and integrity metadata; add meaningful analysis/instruction regressions. Prefer existing graph primitives and unchanged valid generations. Coordinate with U2 before touching analysis.py; U2 owns that file for progress callbacks. Verify a real SQL/no-hit request, genuine failure/stale binding negatives and unchanged authored context. A controlled live Codex retry after installation can verify model behavior separately from deterministic tests.

### U2. Truthful import progress

Own Python import/analysis/GUI-operation progress reporting and tests. Expose optional `progress_percent` in the projected GUI operation, validate its type/range, preserve older operation records and existing CLI/injected analyzer callers. Use deterministic completed milestones and existing asynchronous operation ownership, cancellation and recovery. Coordinate the optional field with U3; no fake timer-derived completion.

### U3. Background import and control surfaces

Own desktop UI/bridge types/assets/style/system notes and frontend tests. Implement import footer progress/spinner, dismissal and pending-start ownership races, discoverable background status/reopen/cancel, Settings asset and the five requested panel groups. Existing independent operation polling should be reused. Preserve modal generation/focus/project/chat identity and responsive composer/footer clearance. Validate original asset hashes and reduced-motion behavior.

U1 and U2 are independent with the stated file boundary. U3 can proceed against the optional progress field while U2 implements it. Root owns integration, documentation, authoritative checks, commits, review and delivery.

## Verification Contract

- Meaningful query/analysis tests cover a real SQL graph with a zero-hit default query and usable supplied context; shared instructions explicitly distinguish normal no-hit from failures. Genuine blocked responses remain blocked, and stale/wrong-bound evidence remains rejected.
- Import progress tests cover stage transitions, no premature100, failure/cancellation, legacy operation records and injected analyzer compatibility. No repository SQL/scripts execute.
- UI tests cover footer percentage/spinner, close/Escape/background while active and while start is pending, continued polling, reopen without redispatch, explicit cancellation, completion/failure while hidden and no late navigation takeover.
- Frontend tests/build/typecheck and applicable native bridge checks verify asset/control integration and existing scope/show-hide/update/zoom behavior. Source review checks narrow-layout clearance and original asset bytes; visual testing remains owner-led.
- Run the finished Python suite and configured lint/format before final simplification/review. Consume the actual completed code-review receipt, apply justified findings, recheck affected boundaries, then deliver supported installed/manual copies with independent source/inventory/health verification. Keep remote CI and live/visual acceptance claims distinct.

## Definition of Done

R1-R6 are implemented and checked; no required in-scope work is left as a future idea. The saved retained import can be retried after the installed correction without erasing its identity/context. The local app and manual engine are refreshed, source changes are reviewable/published through normal Git workflow, and significant outcomes are saved/reopened in Brain.
