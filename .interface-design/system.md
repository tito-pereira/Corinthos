# Corinthos Atlas

## Direction

An owner's engineering world, viewed as a quiet architectural model. Domain: project territory, isolated worktrees, task groups, source ownership, conversation scopes and expanding rings. The central temple is Main; colosseums are projects; the supplied plus tiles invite Create/Import. This spatial composition replaces dashboard cards and the old sidebar.

## Palette and type

Strictly achromatic. Porcelain #fafafa, white #ffffff, pale concrete #e5e5e5, smoke #8a8a8a, graphite #262626 and ink #111111. Error, focus and selected states use weight, labels, outlines and contrast rather than chromatic accents. Supplied raster assets retain original bytes and grayscale treatment; silhouette masks preserve architectural artwork against both page palettes.

Dark Mode reverses the chrome grayscale palette: white becomes charcoal #242424, black becomes white, and intermediate shades reverse linearly. Shared tone variables preserve original light values and alpha. Architectural tiles and the wordmark keep their light-mode grayscale colours: theme-independent silhouette masks remove opaque tile mattes, and the wordmark sits on a neutral white backing. Original image bytes remain unchanged. Settings/loading glyphs still invert and screen-composite. The explicit Settings preference persists locally and defaults to light.

Use the supplied New Logo wordmark image to preserve its exact lettering. No standalone typeface file was supplied; text uses a rounded sans stack with Segoe UI fallback. Base14px, compact labels11px, panel headings18px and dialog headings22px. Weight and tone establish hierarchy.

## Composition

Atlas occupies the application viewport. The wordmark anchors the upper left in a compact surface matching the other windows. A floating project action surface follows selection; a fixed lower chat dock anchors Main/project scope. Settings is bottom-left with Update above it, aligned beside the composer. Narrow windows reserve a separate footer column. Settings centers its heading and omits this footer. Avoid visible grid lines, competing card grids and decorative status colours.

Main's Your Workspace surface contains only its heading and occupied/48 slot numbers; project tiles provide reopening. An existing-project recovery notice appears only for older projects without Atlas placement.

## Depth and spacing

Isometric projection steps82px horizontally and54px vertically. Original tile images use a common platform footprint and floor anchor to align the matrix without changing their bytes or proportions. The centre is level1; three project rings expose8,16,24slots,48total. The next ring opens only when the previous ring is full. Tile names and status remain in accessible descriptions and hover text rather than captions. Asset perspective supplies depth; panels use white translucent surfaces, soft achromatic shadows and thin neutral edges. Spacing base4px; compact controls8/12px, panels16/20px.

## Interaction

Click selects; left-drag pans with a movement threshold so drag never opens a tile. Wheel zoom is bounded and anchored at the pointer; explicit zoom/reset controls support keyboard access. Keyboard activation retains normal button semantics and visible focus. Motion uses transform/opacity, at most180ms for surfaces; reduced-motion removes movement.

Project selection changes both available actions and conversation identity. Returning to the central tile selects Main. SQLite placement uses stable project identity, never recency order. Dialogs, paid-provider admission, operation cancellation and recoverable imports retain their existing behavior. Visual acceptance belongs to the owner by explicit session instruction.

The zoom bar sits on the right with its existing sizing and behavior. Signed scene-relative clearance anchors it 12px above the composer toolbar; the project panel ends 12px above zoom and scrolls internally on short windows. Display project-panel names with at most 32 graphemes including an ellipsis and two lines, preserving their full accessible/hover names. Canvas guidance stays nonvisual. The composer row uses provider text size throughout: provider left, `Main Chat` or the project's name centered, and Show/Hide conversation right. Drag the input grip upward to grow and downward to shrink, bounded to 42-120px; keyboard arrows and Home/End provide the same control.

Compact Atlas controls reuse the Workspace surface: translucent white, 1px neutral edge, 16px radius and a quiet shadow. Update, provider, chat scope, conversation visibility and the wordmark remain separate compact controls. Below 620px the scope sits above provider and visibility controls, clearing the footer column. Settings and loading images retain their original bytes; CSS scales and blends them into the achromatic field.

Import feedback stays at the bottom of its dialog: named phase, server-reported percentage and a small clockwise loading image. Reduced motion retains the image and numeric feedback without rotation. Closing the dialog or choosing Continue in background preserves the operation; Cancel import is an explicit action. Background status reopens the same operation and does not change the active project or conversation on completion.
