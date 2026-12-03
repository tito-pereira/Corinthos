---
name: import-project
description: Register and analyze an external repository through recoverable Python onboarding.
Model Potency:
---

# Import Project

## Python Operation

This entrypoint requires no independent model invocation; leave its potency blank. Python may invoke High analyze-project and Medium documentation work as separate bound stages.

1. Run `corinthos project import --repository PATH`, optionally adding `--name NAME`, `--description TEXT` and `--home PATH`. Preserve the supplied description in PROJECT.md.
2. Python uses shared create-project provisioning, registers the external repository path and reuses/builds/refreshes Graphify before publishing validated analysis/document updates. Static import does not execute repository scripts or modify source.
3. Failed imports retain their identity, description, useful progress and error/stage. Retry with `corinthos project retry --project-id PROJECT_ID`; optional `--home PATH` selects the same catalog.
4. A failed re-import preserves the last good project/context. Controlled discard uses `corinthos project discard --project-id PROJECT_ID`; it must preserve external repositories and existing/user-authored content.
5. Do not delete incomplete folders manually or report readiness before Python validates publication. Resume keeps its established user-facing behavior.

External imports default to Repo Collaborator; `--mode repo_owner` selects the higher policy ceiling subject to verified GitHub capabilities and explicit merge authorization. `--mode no_repo` copies ordinary source into the project's owned `agents/Repo Simulation/` Git repository, leaving the original untouched. Python owns this explicit copy and graph/analysis refresh; no GitHub connection is required for No Repo.
