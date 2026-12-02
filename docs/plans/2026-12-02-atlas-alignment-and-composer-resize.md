# Aligned Atlas and upward composer resizing

## Owner direction

Use the supplied Alignment reference to make the existing cells a regular isometric matrix. Retain the original temple, project and open-slot images, stable slots, ring unlocking, camera and tile interactions. Remove visible captions beneath cells while keeping accessible names and hover information.

Replace the textarea's native resize grip with a bounded grip in the same position: dragging up grows the bottom-anchored input upward; dragging down shrinks it. Preserve its initial two-row size and existing 42-120px bounds, sending, cancellation, transcript expansion and conversation scope. Support pointer cleanup and keyboard resizing.

Move zoom/guidance slightly upward and keep them above the actual provider/chat row during resizing. Align the left footer cluster with the composer. Center the Settings heading and remove the footer cluster only on Settings.

## Implementation

- Keep logical slot coordinates unchanged. Calibrate image scale and floor anchors to a common footprint, using an 82px/54px projection basis matching the reference's steeper diamond.
- Separate world clipping from its guidance/zoom overlay. Observe chat/scene geometry to keep zoom above the composer row without changing camera behavior or clipping guidance at the native minimum window size.
- Add a local pointer/keyboard resize handle; no new dependencies or engine state.
- Center the Settings header with equal side columns, retain Back, and hide Update/Settings/version on that page.

## Verification and delivery

Run focused behavioral tests for resizing, projection, tile selection, settings navigation and overlay clearance, followed by the frontend suite and TypeScript/Vite build. Independently inspect connected source and review minimum-window geometry. Preserve unrelated source edits and original PNG bytes. Refresh the installed User application from committed source and verify its release/runtime identity. The owner performs visual acceptance; no browser, screenshots or provider/model calls are needed.
