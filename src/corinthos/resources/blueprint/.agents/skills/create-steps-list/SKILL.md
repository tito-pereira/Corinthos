---
name: create-steps-list
description: Propose ordered technical tasks for a SQLite-managed Corinthos group.
Model Potency: High
---

# Create Steps List

## Required Actions

1. Run `corinthos engine context --root PROJECT --stage create-steps-list --group GROUP_ID`, adding `--attempt ATTEMPT_ID` when supplied. Project-scoped operations may also receive `--group GROUP_ID` or `--task TASK_ID`. Replace placeholders with the bound identifiers.
2. Require valid, request-bound `ponytail.load` in full mode, `graph.ensure` and `graph.query` receipts. Read the actual loaded instruction body and source-linked graph context. A verified `graph.query` status `no-matches` with exit code `4` is a completed search with zero hits, not a failed action. Use the supplied structural overview and targeted source reads; do not return `blocked` solely because the query has no matches.
3. If the engine already supplied this context, verify its current request, project/worktree, task/attempt and source-generation binding instead of launching duplicate actions. Written slash syntax or another worker's receipt is not current activation evidence.
4. Report missing, failed or stale required actions before proceeding. Python owns refresh, retry and any documented not-applicable outcome.

## Workflow

1. Read the selected idea, group goals and existing task records supplied by Corinthos. SQLite owns IDs, order and statuses; exported Markdown is a readable view.
2. Inspect the relevant source and shared interfaces identified by Graphify. Flag unresolved dependencies; graph separation alone does not prove independence.
3. Propose clear, ordered tasks with descriptions and acceptance criteria using the request's task schema. A step is a task, not an additional planning level.
4. Return the task proposals in `tasks` and describe their dependencies in `report`. Python validates and persists them; do not edit a Markdown checklist to change order or completion.

## Response and Manual Use

Return one JSON object with `status` (success, changes-needed or blocked) and Markdown prose in `report`. Use the additional fields requested by the supplied schema; do not put prose outside the JSON object. Report usage only when actually available from the provider.

For manual use, save the response as RESPONSE.json and run `corinthos engine result --root PROJECT --request REQUEST_ID --file RESPONSE.json`, using the request ID returned by context. Python validates and persists the result in SQLite. Regenerate readable attempt histories with `corinthos engine export --root PROJECT --task TASK_ID`; editing an export does not change the stored record.
