---
name: guide-feature
description: Assess implementation/review evidence and propose the next correction for a Corinthos task.
Model Potency: High
---

# Guide Feature

## Required Actions

1. Run `corinthos engine context --root PROJECT --stage guide-feature --task TASK_ID`, adding `--attempt ATTEMPT_ID` when supplied. Project-scoped operations may also receive `--group GROUP_ID` or `--task TASK_ID`. Replace placeholders with the bound identifiers.
2. Require valid, request-bound `ponytail.load` in full mode, `graph.ensure` and `graph.query` receipts. Read the actual loaded instruction body and source-linked graph context. A verified `graph.query` status `no-matches` with exit code `4` is a completed search with zero hits, not a failed action. Use the supplied structural overview and targeted source reads; do not return `blocked` solely because the query has no matches.
3. If the engine already supplied this context, verify its current request, project/worktree, task/attempt and source-generation binding instead of launching duplicate actions. Written slash syntax or another worker's receipt is not current activation evidence.
4. Report missing, failed or stale required actions before proceeding. Python owns refresh, retry and any documented not-applicable outcome.

## Workflow

1. Read the original task and acceptance criteria plus complete implementation/review histories for the bound attempt.
2. Reconcile concrete findings with actual evidence. Return success only when the original requirements and relevant review/check evidence support it; return blocked for an unresolved prerequisite.
3. For changes-needed, return nonempty focused correction `instructions` while preserving the original goal. Python appends the next attempt and dispatches the common implementation/review loop.
4. Do not implement the correction, dispatch an uncontrolled parallel loop, overwrite prior reports or manage state through Markdown checkboxes.
5. Python may supply a documented not-applicable graph outcome for a deterministic return of an already-supported success. Never invent this exemption or fabricate receipts yourself.

## Response and Manual Use

Return one JSON object with `status` (success, changes-needed or blocked) and Markdown prose in `report`. Use the additional fields requested by the supplied schema; do not put prose outside the JSON object. Report usage only when actually available from the provider.

For manual use, save the response as RESPONSE.json and run `corinthos engine result --root PROJECT --request REQUEST_ID --file RESPONSE.json`, using the request ID returned by context. Python validates and persists the result in SQLite. Regenerate readable attempt histories with `corinthos engine export --root PROJECT --task TASK_ID`; editing an export does not change the stored record.
