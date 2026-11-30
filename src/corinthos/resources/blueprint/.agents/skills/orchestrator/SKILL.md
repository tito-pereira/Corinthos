---
name: orchestrator
description: Describe Python ownership of one selected independent group and its isolated worktree.
Model Potency:
---

# Orchestrator

## Python Operation

This entrypoint requires no independent model invocation; leave its potency blank.

1. Bind exactly one selected implementation group to its project, branch/worktree and ordered SQLite task records. Python owns routing, checkpoints, cancellation and retries.
2. Python starts the group's auto-code loop and records task-attempt histories. Independent groups can run concurrently; dependent work remains ordered.
3. A successful group is validated without merging and supplied to codemaster as an integration candidate. Do not merge independently, select extra groups or add automatic per-merge updaters.
4. For a new manual run use `corinthos engine run --root PROJECT --group GROUP_ID --command-json COMMAND_JSON`; an existing run is followed rather than restarted.
5. Preserve complete histories and report the bound run's actual status. SQLite owns lists and completion state; no legacy task/implementation-groups.md file is authoritative.
