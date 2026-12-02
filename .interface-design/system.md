# Corinthos Atlas

## Direction

An owner's engineering world, viewed as a quiet architectural model. Domain: project territory, isolated worktrees, task groups, source ownership, conversation scopes and expanding rings. The central temple is Main; colosseums are projects; the supplied plus tiles invite Create/Import. This spatial composition replaces dashboard cards and the old sidebar.

## Palette and type

Strictly achromatic. Porcelain #fafafa, white #ffffff, pale concrete #e5e5e5, smoke #8a8a8a, graphite #262626 and ink #111111. Error, focus and selected states use weight, labels, outlines and contrast rather than chromatic accents. Supplied raster assets retain original bytes; runtime grayscale and multiply blend into the white field.

Use the supplied New Logo wordmark image to preserve its exact lettering. No standalone typeface file was supplied; text uses a rounded sans stack with Segoe UI fallback. Base14px, compact labels11px, panel headings18px and dialog headings22px. Weight and tone establish hierarchy.

## Composition

Atlas occupies the application viewport. The wordmark alone anchors the upper left without competing with the central temple. A floating project action surface follows selection; a fixed lower chat dock anchors the active Main/project scope. Settings is the bottom-left icon, with Update stacked above it on every page. Avoid visible grid lines, competing card grids and decorative status colours.

## Depth and spacing

Isometric projection steps92px horizontally and46px vertically. The centre is level1; three project rings expose8,16,24slots,48total. The next ring opens only when the previous ring is full. Asset perspective supplies depth; panels use white translucent surfaces, soft achromatic shadows and thin neutral edges. Spacing base4px; compact controls8/12px, panels16/20px; large world-space gaps remain intentional.

## Interaction

Click selects; left-drag pans with a movement threshold so drag never opens a tile. Wheel zoom is bounded and anchored at the pointer; explicit zoom/reset controls support keyboard access. Keyboard activation retains normal button semantics and visible focus. Motion uses transform/opacity, at most180ms for surfaces; reduced-motion removes movement.

Project selection changes both available actions and conversation identity. Returning to the central tile selects Main. SQLite placement uses stable project identity, never recency order. Dialogs, paid-provider admission, operation cancellation and recoverable imports retain their existing behavior. Visual acceptance belongs to the owner by explicit session instruction.

Guidance forms four lines above the left-side zoom bar; the existing zoom controls keep their sizing and behavior. The composer row uses the provider text size throughout: provider left, `Main Corinthos chat` or `"X" project chat` centered, and Show/Hide conversation right. This row replaces the previous welcome/page heading and duplicate conversation label.
