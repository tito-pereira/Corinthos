---
name: clean-reports
description: Regenerate readable report views while retaining authoritative task-attempt history.
Model Potency:
---

# Clean Reports

## Python Operation

This entrypoint requires no independent model invocation; leave its potency blank.

1. Bind the explicit project and TASK_ID. Task descriptions and every implementation/review attempt remain in project SQLite until their required consumers have acknowledged them.
2. Run `corinthos engine export --root PROJECT --task TASK_ID` to regenerate task-description.md, implement-report.md and review-report.md as readable history views.
3. Python may remove only explicitly owned temporary artifacts after durable continuity and required history have been retained. Do not clear SQLite report bodies, delete unknown/user-authored files or recreate a task-improvement.md lifecycle.
4. Return the actual export/cleanup outcome. If continuity prose must be synthesized, that separate reasoning may use Medium; routine export/cleanup does not call a model.
