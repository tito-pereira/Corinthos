---
name: validate-feature
description: Validate an exact group candidate without merging it into main.
Model Potency:
---

# Validate Feature

## Required Actions

1. Run `corinthos engine context --root PROJECT --stage validate-feature --group GROUP_ID` when source-impact context is required. Verify the current source revision and supplied `graph.ensure` and `graph.query` receipts.
2. Read the actual check commands and graph evidence from the bound context. Deterministic test execution does not need a separate Ponytail model call; graph output never replaces tests.
3. Report unavailable or stale required evidence instead of claiming the actions succeeded.

## Workflow

For deterministic check execution use `corinthos project validate --root PROJECT --group GROUP_ID`. This runs configured testing/checks.json commands without merging. The full codemaster pipeline records validation evidence automatically; do not launch duplicate checks when current bound evidence was supplied.

1. Validate the exact group candidate and record commands, exit outcomes and source revision actually tested.
2. Perform the relevant CI-like checks without merging or pushing main. Preserve required checks.
3. Return a supported success, changes-needed or blocked `status`, Markdown `report`, and the requested PR/candidate references in one JSON object.
4. Python retains the evidence and controls subsequent integration. In manual use, submit the JSON with `corinthos engine result --root PROJECT --request REQUEST_ID --file RESPONSE.json`.
