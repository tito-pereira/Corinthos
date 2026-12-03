# Dark Mode and Workspace count

Approved directly by the owner on 2026-12-03.

- Main's Your Workspace panel retains its heading and occupied/48 slot numbers. Remove Resume Project. Tiles still open projects; unplaced legacy-project recovery remains in its existing status area.
- The Settings Dark Mode switch controls one persistent local display preference, defaulting to light. It applies across Main, Project, Settings and dialogs; storage failure keeps the current window usable.
- In dark mode, white maps to charcoal #242424, black maps to white, and intermediate grayscale values reverse between those endpoints. Preserve gradients, alpha, typography, geometry and interactions. Invert supplied artwork at runtime without changing asset bytes.
- Use shared CSS color values and artwork compositing, rather than a whole-page filter that can affect fixed dialogs or native popup rendering. Keep the existing design system and no added dependency.
- Verify theme switching/reopening/persistence/storage failure, count-only Workspace, tile navigation and legacy recovery with functional tests. Independently compare non-color CSS declarations, run frontend tests/typecheck/build, and obtain a bounded independent review. The owner performs visual acceptance.
- Update documentation and Brain, publish the follow-up on the existing PR, and refresh the supported local installation. Python runtime behavior is unchanged; do not repeat unrelated provider or Python regression work.
