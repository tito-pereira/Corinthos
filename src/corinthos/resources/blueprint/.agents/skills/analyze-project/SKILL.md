---
name: analyze-project
description: Produce source-bound technical project context using Graphify and retained project documentation.
Model Potency: High
---

# Analyze Project

## Required Actions

1. Run `corinthos engine context --root PROJECT --stage analyze-project` for the explicitly bound managed project.
2. Require valid, request-bound `ponytail.load`, `graph.ensure` and `graph.query` receipts. Read the actual loaded guidance and source-linked graph context. If Python already supplied bound context, validate those receipts instead of creating duplicate requests. A verified `graph.query` status `no-matches` with exit code `4` is a completed search with zero hits, not a failed action. Use the supplied structural overview and targeted source reads; do not return `blocked` solely because the query has no matches.
3. Check project/repository/worktree identity, source generation and freshness. Report missing/stale/failed actions; do not claim successful tool use from slash syntax or another run's receipt.

## Workflow

1. Read the user-authored project description and the five managed context documents. Business purpose comes from those sources; do not invent historical decisions or user intent.
2. Reuse a valid associated Graphify generation. When it is missing or stale, Python refreshes it before supplying current evidence. Use targeted source/configuration reads when graph context is incomplete; do not reread the entire repository by default.
3. Explain evidenced architecture, entrypoints, interfaces, dependencies, testing configuration and technical unknowns. Distinguish observations, inferences and unavailable verification; finding test files does not prove tests passed.
4. Return technical Markdown in `report` and any document updates explicitly requested by the response schema. Include project/repository/worktree, source commit or dirty fingerprint, graph generation and relevant input freshness supplied by Python.
5. Python validates/publishes the current report as context/ANALYSIS.md and records history. Preserve user-authored content and the fixed five context filenames. Static analysis must not run repository scripts, install dependencies, mutate source or make commits.

## Response and Manual Use

Return one JSON object with `status` (success, changes-needed or blocked) and Markdown prose in `report`, plus only the structured fields required by the request schema. Preserve explicit project/request identities and report provider usage only when available.

For manual use, save RESPONSE.json and run `corinthos engine result --root PROJECT --request REQUEST_ID --file RESPONSE.json`. Python validates and persists the result; editing exported Markdown never edits authoritative SQLite records.
