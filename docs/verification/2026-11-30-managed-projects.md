# Managed application verification - 2026-11-30

This verifies the [approved managed-project plan](../plans/2026-11-30-managed-projects-and-gui.md): managed local storage, external repository registration, recoverable Python onboarding, model tiers and retained desktop integration. Visual review was explicitly assigned to the owner; no automated visual acceptance is claimed.

## Observed checks

- Full final Python regression: **249 passed, 3 skipped** in 258.54 seconds on Windows. Two skips require symlink privileges; one requires Linux process subreaping.
- Frontend: **35 passed** across four files. TypeScript checking and Vite production build passed.
- Ruff lint and formatting passed. Changed-file whitespace and personal-path/credential checks passed.
- Real fixtures cover selected groups, ordered task attempts, serial candidate integration, source freshness, cancellation, graph isolation and a README-only project's first implementation.
- The private installer runtime staged all 74 verified dependency wheels under embedded CPython 3.14.10. Imports, actual Graphify extraction/query, candidate health and compiled launcher version checks passed.
- Update/install/release checks passed 46 focused cases after the machine-update trust fix, including PowerShell parsing. These checks do not establish actual elevation or ACL enforcement.
- The refreshed standalone distribution contains 88 manifest-owned files. Its installed CLI passed default project listing, external import/analysis, High-potency group context with actual Ponytail/Graphify receipts, and group proposal persistence. The external source stayed unchanged. Earlier smoke checks also exercised task/report exports.

## Review and disposition

Compound Engineering completed review run `20261130-164108-5b1d3e43` against `0169b6b`. Its verdict for that snapshot was Not ready, with thirteen findings. The caller applied all thirteen and ran the final regressions above; none is deferred. The review receipt remains an immutable record of the earlier snapshot.

| Findings | Result and regression evidence |
| --- | --- |
| 1, 2, 12 | Import jobs commit atomically; discard retains supplied descriptions; migration records durable source-bound intent before provisioning. Fault-injection cases prove retries and preservation. |
| 3 | Group planning binds an idea, supplies a bounded response contract and persists accepted proposals with recoverable worktree allocation. |
| 4 | Machine finish uses protected active/previous helpers and an administrator-owned verified snapshot before candidate execution. User-writable staged helpers are not executed elevated. |
| 5 | A single run claim spans workers, commit and integration, with fresh repository binding checks. |
| 6 | A verified no-code inventory permits initial planning while real extraction failures still fail. |
| 7, 8 | Delayed start/execution responses remain bound to their initiating dialog generation; closed starts request cancellation and replacement dialogs remain open. |
| 9, 10, 11 | CLI discovery retains legacy recents, already-integrated candidates show correctly, and analysis records stay out of coding-run history. |
| 13 | Stale read-only planning results are rejected while intentional implementation edits remain supported. |

A separate bounded read-only verifier confirmed findings 1, 2 and 7 through 12 against source and tests; another confirmed the machine-update trust control flow. Those checks did not rerun the full review workflow or claim live installation acceptance.

## Verification limits

Actual desktop installation replacement, administrator ACL promotion, a local Rust-native build and live Claude/Codex authentication or billing were not exercised. The retained desktop GUI has functional tests; its visual review belongs to the owner. A source implementation or open pull request is not an installed release or a merged default branch.

Dynamic group admission, automatic per-merge code/docs updates, Atlas, graph UI, evaluator twins and hosted schedules remain outside this batch.
