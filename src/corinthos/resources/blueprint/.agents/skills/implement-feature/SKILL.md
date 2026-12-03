---
name: implement-feature
description: Implement the bound Corinthos task attempt using explicit core tooling.
Model Potency: High
---

# Implement Feature

## Required Actions

1. Run `corinthos engine context --root PROJECT --stage implement-feature --task TASK_ID`, adding `--attempt ATTEMPT_ID` when supplied. Project-scoped operations may also receive `--group GROUP_ID` or `--task TASK_ID`. Replace placeholders with the bound identifiers.
2. Require valid, request-bound `ponytail.load` in full mode, `graph.ensure` and `graph.query` receipts. Read the actual loaded instruction body and source-linked graph context. A verified `graph.query` status `no-matches` with exit code `4` is a completed search with zero hits, not a failed action. Use the supplied structural overview and targeted source reads; do not return `blocked` solely because the query has no matches.
3. If the engine already supplied this context, verify its current request, project/worktree, task/attempt and source-generation binding instead of launching duplicate actions. Written slash syntax or another worker's receipt is not current activation evidence.
4. Report missing, failed or stale required actions before proceeding. Python owns refresh, retry and any documented not-applicable outcome.

## Workflow

1. Read the stable task goal, acceptance criteria, current attempt instructions, prior implementation/review evidence and relevant project guidance.
2. Work only in the bound worktree and authorized paths. Reuse existing patterns and implement the smallest complete change, including affected callers, tests and configuration.
3. Use the core graph adapter for focused `graph.path` or `graph.explain` follow-ups when needed. Run the smallest relevant checks; repeat evidence only after invalidating changes or a concrete unresolved concern.
4. Report changes, checks actually run, limitations and blockers in `report`. Preserve validation and required verification. Implementation success is phase completion, not independent review, task acceptance or integration.

## Response and Manual Use

Return one JSON object with `status` (success, changes-needed or blocked) and Markdown prose in `report`. Use the additional fields requested by the supplied schema; do not put prose outside the JSON object. Report usage only when actually available from the provider.

For manual use, save the response as RESPONSE.json and run `corinthos engine result --root PROJECT --request REQUEST_ID --file RESPONSE.json`, using the request ID returned by context. Python validates and persists the result in SQLite. Regenerate readable attempt histories with `corinthos engine export --root PROJECT --task TASK_ID`; editing an export does not change the stored record.
