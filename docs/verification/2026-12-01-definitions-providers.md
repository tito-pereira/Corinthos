# Definitions and native provider verification - 2026-12-01

This record covers the [approved Definitions plan](../plans/2026-12-01-1008-feat-definitions-provider-integration-plan.md). The owner assigns visual review to themselves; no browser, screenshot or visual acceptance is claimed.

## Functional evidence

- Full Python regression before simplification: **379 passed, 3 skipped** in 284.53 seconds on Windows. The skips cover two privileged symlink cases and Linux-only subreaping.
- Project-wide Ruff lint and formatting passed for **150 Python files**.
- Full frontend suite: **44 passed**. TypeScript checking and the production Vite build passed.
- Native desktop-feature library suite: **23 passed**, including real Python sidecar handshake, signed-out project rejection, isolated paid-account initialization/idempotence, path selection and explicit RPC admission. The desktop binary also passed a feature-enabled compile check.
- All four vendor adapter test files: **67 passed**. Controlled protocol processes cover native account/catalog/result normalization; account proof survives catalog-only failures, free/API accounts remain distinct, and unsupported quota stays unavailable.
- Curated export: **7 passed**, including imports of real exported settings, dispatch and all four adapters with GUI/application modules unavailable.

After simplification and stronger regression proof, the full Windows Python suite passed **398 tests with the same 3 skips** in 263.31 seconds. Ruff lint/format passed for **151 files**, and the full frontend suite passed **45 tests** with a successful TypeScript/production build. New cases verify coherent account/model snapshots during reconnect/provider switches, already-running cancellation and descendant cleanup, active Gemini session cancellation, executable replacement identities, and selected-group allowance denial.

Backend tests additionally cover shared public paid admission, custom-command bypass rejection, queued provider/model capture, expiry refresh, account-switch invalidation, cancellation during refresh-lock contention, retained task/planning fields and requested-versus-reported model identity.

## Codex live acceptance

The actual installed Codex **0.167.0** client automatically resolved to its packaged native executable. Native account inspection reported an eligible paid plan, ten models, one usage window and ordinary usage permission. No credentials were copied or inspected by Corinthos.

Two bounded responses were verified:

1. A direct structured response using an available model returned the exact requested success/report object. Native usage reported **28,719 input and 24 output tokens**.
2. The integrated asynchronous connection completed, populated isolated global SQLite settings and remembered the connected provider. A real owned conversation worker used the selected Medium model **gpt-6.2-sol** and returned the exact requested marker. Native usage reported **28,891 input tokens**, including **15,488 cached input tokens**, and **12 output tokens**.

The native execution events did not report actual model identity; it remains unknown separately from the requested model. Both tasks prohibited tool use and project changes. Temporary state preserved the owner's real preferences, project data and repository files.

## Evidence limits

Claude, Gemini and Grok integrations use researched native interfaces and controlled protocol fixtures. No live account probe, sign-in or model call was made for those providers. These fixtures do not establish the owner's subscriptions or compatibility with every future vendor version. Initial Claude allowance and Gemini subscription quota can remain unavailable.

Native compilation, bridge tests, frontend functional tests, live Codex behavior, owner visual acceptance and release publication are separate evidence. No default-branch merge or signed release is claimed here.
