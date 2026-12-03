# Atlas layout polish

## Approved changes

Keep the existing monochrome Atlas and interaction behavior. Remove the Atlas suffix beside the wordmark. Move the unchanged zoom controls to the left, with Drag to explore, Scroll to zoom, available slots and current level on four separate lines above them.

Replace the old conversation labels and welcome/page heading with one centered composer heading: `Main Corinthos chat` or `"X" project chat`. Keep it on the provider's row and at the same text size, with provider left and Show/Hide conversation right. Preserve scoped conversations, expansion, sending, cancellation and access guards.

Rename the visible Definitions interface to Settings. Put Update above Settings in the bottom-left footer on every page, with one Update entry point. Keep internal component/state identifiers to avoid an unrelated refactor.

## Implementation

- Canvas: relocate the existing controls and stack guidance without changing camera, pointer or keyboard code.
- Chat/application: simplify the heading, move the toggle into the composer row, remove the wordmark suffix and stack footer actions.
- Settings: update its visible heading and remove its duplicate header Update action.
- Update the maintained design patterns and GUI documentation, then refresh the existing User installation from the committed source.

## Verification

Run the relevant existing frontend interaction/provider/lifecycle tests, TypeScript checking and production build. Independently inspect the complete change and installed source/release identity. The owner explicitly performs visual acceptance; no browser, screenshots or provider/model calls are required. Preserve the existing Cargo edit, lockfile and two November plans.
