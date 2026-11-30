---
name: auto-code
description: Invoke the deterministic ordered-task and attempt loop for a bound implementation group.
Model Potency:
---

# Auto Code

## Python Operation

This entrypoint requires no independent model invocation; leave its potency blank.

1. Receive the explicit project and selected GROUP_ID. Python loads its ordered tasks from SQLite; each step is one task.
2. Use `corinthos engine run --root PROJECT --group GROUP_ID --command-json COMMAND_JSON` only when starting a new run. If Python already owns the run, follow that bound run instead of launching nested orchestration.
3. Python dispatches create-feature, implement-feature, review-feature and guide-feature using their configured model tiers. Corrections append numbered attempts without changing the original task goal or erasing reports.
4. Continue the same implementation/review/guidance loop until supported success, interruption or a recorded blocker. There are no separate create-improvement or guide-improvement stages.
5. Return the actual run outcome. Group validation does not merge code; codemaster owns serial integration. Never update a Markdown checklist to claim task success.
