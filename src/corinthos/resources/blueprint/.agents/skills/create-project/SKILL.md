---
name: create-project
description: Create or ensure a managed Corinthos project through shared Python provisioning.
Model Potency:
---

# Create Project

## Python Operation

This entrypoint requires no independent model invocation; leave its potency blank.

1. Run `corinthos project create --name NAME --description TEXT`, optionally adding `--repository PATH` and `--home PATH`.
2. Python creates or updates the managed project layout and registration, preserving identity and existing authored context. The source repository remains at the selected external location.
3. The fixed context set is PROJECT.md, DECISIONS.md, ARCHITECTURE.md, CURRENT_STATE.md and ANALYSIS.md. Testing definitions belong in testing/; remaining runtime artifacts belong under agents/.
4. Never modify the installed engine, copy/move the repository, recreate Markdown planning databases or reset existing records. Return the actual Python result and any required input/error.
