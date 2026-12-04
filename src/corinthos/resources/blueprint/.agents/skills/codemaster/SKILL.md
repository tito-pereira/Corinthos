---
name: codemaster
description: Assess group integration evidence while Python serializes validation and integration.
Model Potency: High
---

# Codemaster

## Python Invocation

For a new manual execution, use `corinthos engine codemaster --root PROJECT --group GROUP_ID --command-json COMMAND_JSON`, repeating `--group` for the selected independent groups. Python owns execution, CI validation, pull-request publication and serial integration. `--local` validates candidates without remote publication. If this skill is already running as a bound integration assessment, consume its supplied request instead of starting another codemaster.

The stored repository mode controls publication. Repo Collaborator stops at one pull request per accepted group. Repo Owner retains an exact tested candidate awaiting explicit user authorization; inspect with `corinthos engine integrations --root PROJECT` and authorize selected IDs only when the user requests it with `corinthos engine authorize-integrations --root PROJECT --candidate CANDIDATE_ID`. No Repo integrates the tested candidate into its owned local Git main without GitHub. All modes retain the paid-provider requirement. Workers must not push, open pull requests or merge independently; Python checks current policy, source and verified GitHub capabilities. A requested mode is not proof of GitHub ownership or permission.

For a queued or uncertain merge response, use `corinthos engine reconcile-integrations --root PROJECT`, optionally adding `--candidate CANDIDATE_ID`. This verifies the existing request without submitting another merge. Keep unresolved outcomes explicit, and do not authorize archived candidates or treat archived output as applied.

## Required Actions

1. Run `corinthos engine context --root PROJECT --stage codemaster`, adding `--attempt ATTEMPT_ID` when supplied. Project-scoped operations may also receive `--group GROUP_ID` or `--task TASK_ID`. Replace placeholders with the bound identifiers.
2. Require valid, request-bound `ponytail.load` in full mode, `graph.ensure` and `graph.query` receipts. Read the actual loaded instruction body and source-linked graph context. A verified `graph.query` status `no-matches` with exit code `4` is a completed search with zero hits, not a failed action. Use the supplied structural overview and targeted source reads; do not return `blocked` solely because the query has no matches.
3. If the engine already supplied this context, verify its current request, project/worktree, task/attempt and source-generation binding instead of launching duplicate actions. Written slash syntax or another worker's receipt is not current activation evidence.
4. Report missing, failed or stale required actions before proceeding. Python owns refresh, retry and any documented not-applicable outcome.

## Workflow

1. Consume the selected group's validation evidence and complete task-description, implementation and review histories across attempts.
2. Assess concrete integration risks, dependencies and conflicts against the exact candidate and current main revisions supplied by Python. Task success and group validation differ from integration success.
3. A changed head or base invalidates prior candidate evidence. Python must refresh the correct source snapshot before it is used as current evidence.
4. Return findings and a supported outcome. Python owns the queue, exact-candidate checks and serial Git integration; do not merge independently or change updater scheduling.
5. Preserve histories until their consumption is acknowledged. Deterministic integration may receive documented not-applicable dispositions from Python rather than a separate model call.

## Response and Manual Use

Return one JSON object with `status` (success, changes-needed or blocked) and Markdown prose in `report`. Use the additional fields requested by the supplied schema; do not put prose outside the JSON object. Report usage only when actually available from the provider.

For manual use, save the response as RESPONSE.json and run `corinthos engine result --root PROJECT --request REQUEST_ID --file RESPONSE.json`, using the request ID returned by context. Python validates and persists the result in SQLite. Regenerate readable attempt histories with `corinthos engine export --root PROJECT --task TASK_ID`; editing an export does not change the stored record.
