---
name: review-feature
description: Independently review the bound Corinthos task attempt without editing its implementation.
Model Potency: High
---

# Review Feature

## Required Actions

1. Run `corinthos engine context --root PROJECT --stage review-feature --task TASK_ID`, adding `--attempt ATTEMPT_ID` when supplied. Project-scoped operations may also receive `--group GROUP_ID` or `--task TASK_ID`. Replace placeholders with the bound identifiers.
2. Require valid, request-bound `ponytail.load` in full mode, `graph.ensure` and `graph.query` receipts. Read the actual loaded instruction body and source-linked graph context. For review-feature, both complete main and complete review instruction bodies must be loaded; a pointer to /ponytail-review is insufficient. A verified `graph.query` status `no-matches` with exit code `4` is a completed search with zero hits, not a failed action. Use the supplied structural overview and targeted source reads; do not return `blocked` solely because the query has no matches.
3. If the engine already supplied this context, verify its current request, project/worktree, task/attempt and source-generation binding instead of launching duplicate actions. Written slash syntax or another worker's receipt is not current activation evidence.
4. Report missing, failed or stale required actions before proceeding. Python owns refresh, retry and any documented not-applicable outcome.

## Workflow

1. Read the implementation report, original goal/acceptance criteria, current attempt instructions and earlier findings.
2. Review independently. Inspect the actual diff, connected callers and tests, using graph evidence to identify affected areas. Do not modify implementation code.
3. Report concrete defects with a reproducible case and practical consequence in `findings`. Distinguish extracted relationships from inferred ones; neither replaces inspecting source.
4. Reuse valid check evidence. Rerun a check for a specific unresolved concern and report what was actually checked.
5. Return a supported success, changes-needed or blocked status. A clean review may say No actionable findings; it does not authorize merging. Put Ponytail's full review prose inside the JSON `report` field.

## Response and Manual Use

Return one JSON object with `status` (success, changes-needed or blocked) and Markdown prose in `report`. Use the additional fields requested by the supplied schema; do not put prose outside the JSON object. Report usage only when actually available from the provider.

For manual use, save the response as RESPONSE.json and run `corinthos engine result --root PROJECT --request REQUEST_ID --file RESPONSE.json`, using the request ID returned by context. Python validates and persists the result in SQLite. Regenerate readable attempt histories with `corinthos engine export --root PROJECT --task TASK_ID`; editing an export does not change the stored record.
