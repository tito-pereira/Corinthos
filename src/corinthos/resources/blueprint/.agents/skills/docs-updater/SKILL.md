---
name: docs-updater
description: Update durable project documentation using accepted source and implementation evidence.
Model Potency: Medium
---

# Docs Updater

## Required Actions

1. Run `corinthos engine context --root PROJECT --stage docs-updater`, adding `--attempt ATTEMPT_ID` when supplied. Project-scoped operations may also receive `--group GROUP_ID` or `--task TASK_ID`. Replace placeholders with the bound identifiers.
2. Require valid, request-bound `ponytail.load` in full mode, `graph.ensure` and `graph.query` receipts. Read the actual loaded instruction body and source-linked graph context. A verified `graph.query` status `no-matches` with exit code `4` is a completed search with zero hits, not a failed action. Use the supplied structural overview and targeted source reads; do not return `blocked` solely because the query has no matches.
3. If the engine already supplied this context, verify its current request, project/worktree, task/attempt and source-generation binding instead of launching duplicate actions. Written slash syntax or another worker's receipt is not current activation evidence.
4. Report missing, failed or stale required actions before proceeding. Python owns refresh, retry and any documented not-applicable outcome.

## Workflow

1. Read accepted implementation/review/integration evidence and the exact source snapshot the documentation describes.
2. Update context/PROJECT.md, context/ARCHITECTURE.md, context/CURRENT_STATE.md, README and relevant supporting documentation as needed. Date capability snapshots and distinguish implemented behavior from plans.
3. Preserve necessary technical detail, rationale, source provenance, active-worker context and user sections. Concise prose must remain complete.
4. Do not edit implementation code, change SQLite state by editing generated Markdown or delete evidence before codemaster consumes it. Python owns retention and cleanup.
5. A prose-only formatting operation may receive an explicit not-applicable graph disposition from Python. Never silently omit required actions or claim an unexecuted query.

## Response and Manual Use

Return one JSON object with `status` (success, changes-needed or blocked) and Markdown prose in `report`. Use the additional fields requested by the supplied schema; do not put prose outside the JSON object. Report usage only when actually available from the provider.

For manual use, save the response as RESPONSE.json and run `corinthos engine result --root PROJECT --request REQUEST_ID --file RESPONSE.json`, using the request ID returned by context. Python validates and persists the result in SQLite. Regenerate readable attempt histories with `corinthos engine export --root PROJECT --task TASK_ID`; editing an export does not change the stored record.
