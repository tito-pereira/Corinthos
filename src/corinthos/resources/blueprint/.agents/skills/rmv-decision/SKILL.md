---
name: rmv-decision
description: Deterministic Python remove operation for project decision.
Model Potency:
---

# Rmv Decision

## Python Operation

This entrypoint requires no independent model invocation; leave its potency blank.

1. Bind the explicit managed project and validated record identifier where applicable.
2. Run `corinthos engine rmv-decision --root PROJECT --id RECORD_ID`. Python owns SQLite access, validation and dependency/history preservation.
3. Return the stored list or actual operation result without inventing records or altering approval. Empty list views display `Nothing Yet`.
4. Do not edit Markdown exports to change authoritative data or delete project folders as a substitute for this operation.
