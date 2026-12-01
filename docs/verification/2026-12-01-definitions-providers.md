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

## Review and fixes

Compound Engineering completed full review `20261201-155517-a0ddbab5` against source `449071c`, with ten reviewers and a separate validator. Its original verdict was Not ready with eleven findings. The implementation then addressed all eleven:

| Findings | Result |
| --- | --- |
| 1 | Custom commands capture account binding at admission and recheck before every call; queued and serial work retain the same adapter. |
| 2, 10 | Native planning failures preserve their status without importing proposals; optional JSON findings survive normalization and SQLite retention. |
| 3, 6, 7 | Guarded exit status is read after cleanup; blocked protocol writes remain cancellable; cleanup failures retain ownership and can retry before leases are released. |
| 4, 11 | Queued operations retain status/cancel controls while locked; startup cannot replace explicit navigation. |
| 5 | Codex inherits native permission policy, with explicit read-only restriction for canonical project analysis. |
| 8, 9 | Admission rechecks eligibility and allowance from coherent snapshots; manual and worker verification share one exclusion lock. |

Additional regression proof protects a manual model choice from an overlapping initial recommendation and preserves inherited GUI-worker ownership during verification. The prior review receipt remains a record of the reviewed snapshot; it is not rewritten as a review of later fixes.

Final post-fix checks passed **458 Python tests with 5 platform skips**, **53 frontend tests**, TypeScript/Vite production build, Ruff lint/format and all **23 native bridge tests**. The additional skips cover the actual POSIX guardian contract; simulated guardian and real Windows process-tree checks passed.

## Local distribution

The production Windows desktop and private CPython **3.14.10** engine were built from `df5b510` and installed successfully in User scope. Setup reached **100%**, including the previous 95% failure point. The installed marker is **345,126 bytes** with **4,772 inventory entries**; the corrected marker bound accepts this complete inventory.

All **54 installed Python source files** match the maintained source after newline normalization. Installed runtime/Update admission, normal sidecar handshake/settings/version/shutdown and CLI version checks pass. Normal saved Windows environment discovery finds the expected Codex binary. First launch remains neutral, with no preferred provider. No live provider call was made during installed verification.

The separate manual copy contains **99 verified manifest-owned files**. Its existing environment and unowned contents were preserved, with backups retained outside the copy. Neither the manual export nor its manifest contains credentials or runtime/project state.

## Codex live acceptance

The actual installed Codex **0.167.0** client automatically resolved to its packaged native executable. Native account inspection reported an eligible paid plan, ten models, one usage window and ordinary usage permission. No credentials were copied or inspected by Corinthos.

Three bounded responses were verified:

1. A direct structured response using an available model returned the exact requested success/report object. Native usage reported **28,719 input and 24 output tokens**.
2. The integrated asynchronous connection completed, populated isolated global SQLite settings and remembered the connected provider. A real owned conversation worker used the selected Medium model **gpt-6.2-sol** and returned the exact requested marker. Native usage reported **28,891 input tokens**, including **15,488 cached input tokens**, and **12 output tokens**.
3. After the review fixes, a real owned `guide-feature` response used the revised strict schema and native permission defaults. Its exact report and structured findings decoded correctly. Native call usage reported **28,354 input tokens**, **55 output tokens** and **13 reasoning tokens**.

The native execution events did not report actual model identity; it remains unknown separately from the requested model. All three tasks prohibited tool use and project changes. Temporary state preserved the owner's real preferences, project data and repository files.

## Evidence limits

Claude, Gemini and Grok integrations use researched native interfaces and controlled protocol fixtures. No live account probe, sign-in or model call was made for those providers. These fixtures do not establish the owner's subscriptions or compatibility with every future vendor version. Initial Claude allowance and Gemini subscription quota can remain unavailable.

Native compilation, bridge tests, frontend functional tests, live Codex behavior, owner visual acceptance and release publication are separate evidence. No default-branch merge or signed release is claimed here.

## CI fixture follow-up

The first remote run exposed environment assumptions in verification code: pytest's checkout-contained base directory conflicted with deliberate repository-executable/export exclusion, Linux Python symlinks needed canonical expectations, and Windows PowerShell inherited a different host's module path. Discovery/export fixtures now use appropriate isolated paths and marker checks let the selected shell initialize its own module search. The production exclusion and inventory bounds remain in force.

Windows product/desktop smoke checks now first prove that signed-out project initialization is denied without creating a directory, then seed explicit paid account proof in disposable SQLite state for their project-only checks. The synthetic fixture has no models and denies provider dispatch. No real account is accessed. Remote rerun results are separate from the local results above.

A local rerun with the CI base-directory layout passed 457 tests with 5 skips and exposed one further fixture inheriting the developer checkout's existing legacy workspace. That unmanaged-import fixture now lives outside the checkout; its six-test module passed after correction. The actual installed private runtime also passed the new signed-out-denial/synthetic-access smoke helper. These follow-ups change verification code only, so the installed runtime source remains the reviewed `df5b510` build.

All six Python matrix jobs and the Windows desktop foundation passed on CI candidate `be52631`. Its product installation reached 100% before an obsolete 17-skill assertion failed; that assertion now matches the approved 21-skill blueprint. The actual installed private runtime independently returned all 21 skills, and the script parser check passed. The full installer/reinstall/uninstall pipeline on the latest source still requires its remote rerun; it is not claimed green.
