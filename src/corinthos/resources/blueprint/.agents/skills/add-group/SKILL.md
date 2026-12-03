---
name: add-group
description: Plan independent implementation groups for an idea; Python persists the resulting records.
Model Potency: High
---

# Add Group

## Required Actions

1. Run `corinthos engine context --root PROJECT --stage add-group --idea IDEA_ID` for the explicitly bound managed project and selected idea.
2. Require valid, request-bound `ponytail.load`, `graph.ensure` and `graph.query` receipts. Read the actual loaded guidance and source-linked graph context. If Python already supplied bound context, validate those receipts instead of creating duplicate requests. A verified `graph.query` status `no-matches` with exit code `4` is a completed search with zero hits, not a failed action. Use the supplied structural overview and targeted source reads; do not return `blocked` solely because the query has no matches.
3. Check project/repository/worktree identity, source generation and freshness. Report missing/stale/failed actions; do not claim successful tool use from slash syntax or another run's receipt.

## Workflow

1. Read the selected idea, existing groups, project context and relevant source interfaces. A group contains ordered tasks; do not introduce another hierarchy level.
2. Propose the smallest useful groups with explicit goals and acceptance boundaries. Check shared interfaces, files, data formats and integration dependencies; graph separation alone does not establish independence.
3. Independent groups may execute concurrently with one orchestrator and a separate branch/worktree each. Put dependent work into ordered tasks or report the dependency before claiming parallel independence.
4. Return group proposals using the supplied schema. Python validates identity, allocates worktrees and stores records. Do not create or edit an implementation-group Markdown list as authoritative state.
5. Inserting an already defined group is deterministic and needs no model call: `corinthos engine add-group --root PROJECT --title TITLE --idea IDEA_ID --worktree PATH`. The High tier applies to planning/independence reasoning, not the SQL insertion.

## Response and Manual Use

Return one JSON object with `status` (success, changes-needed or blocked) and Markdown prose in `report`, plus only the structured fields required by the request schema. Preserve explicit project/request identities and report provider usage only when available.

For manual use, save RESPONSE.json and run `corinthos engine result --root PROJECT --request REQUEST_ID --file RESPONSE.json`. Python validates and persists the result; editing exported Markdown never edits authoritative SQLite records.
