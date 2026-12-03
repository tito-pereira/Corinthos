---
name: code-updater
description: Perform scoped source cleanup with explicit impact evidence and preserved behavior.
Model Potency: High
---

# Code Updater

## Required Actions

1. Run `corinthos engine context --root PROJECT --stage code-updater`, adding `--attempt ATTEMPT_ID` when supplied. Project-scoped operations may also receive `--group GROUP_ID` or `--task TASK_ID`. Replace placeholders with the bound identifiers.
2. Require valid, request-bound `ponytail.load` in full mode, `graph.ensure` and `graph.query` receipts. Read the actual loaded instruction body and source-linked graph context. A verified `graph.query` status `no-matches` with exit code `4` is a completed search with zero hits, not a failed action. Use the supplied structural overview and targeted source reads; do not return `blocked` solely because the query has no matches.
3. If the engine already supplied this context, verify its current request, project/worktree, task/attempt and source-generation binding instead of launching duplicate actions. Written slash syntax or another worker's receipt is not current activation evidence.
4. Report missing, failed or stale required actions before proceeding. Python owns refresh, retry and any documented not-applicable outcome.

## Workflow

1. Read the accepted changes, source revision, active-work constraints and retained task/attempt evidence.
2. Query source references before deleting or consolidating code. Identify concrete obsolete or duplicated code within the authorized cleanup scope.
3. Preserve callers, validation, error handling and useful tests. Verify changes and undo only attributable failed cleanup work; preserve unrelated user and worker changes.
4. Retain changes, checks, rollback details and remaining limitations in `report`. Python invalidates the graph after source edits and refreshes it before later use.
5. Do not delete attempt history or continuity. This skill does not decide updater scheduling or introduce after-every-merge cleanup.

## Response and Manual Use

Return one JSON object with `status` (success, changes-needed or blocked) and Markdown prose in `report`. Use the additional fields requested by the supplied schema; do not put prose outside the JSON object. Report usage only when actually available from the provider.

For manual use, save the response as RESPONSE.json and run `corinthos engine result --root PROJECT --request REQUEST_ID --file RESPONSE.json`, using the request ID returned by context. Python validates and persists the result in SQLite. Regenerate readable attempt histories with `corinthos engine export --root PROJECT --task TASK_ID`; editing an export does not change the stored record.
