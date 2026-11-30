---
name: add-decision
description: Summarize an explicitly supplied or approved decision without inventing approval.
Model Potency: Medium
---

# Add Decision

## Workflow

1. Read the supplied decision and its approval provenance. Preserve the owner's meaning, scope, uncertainty and rationale; never manufacture approval or make the decision on the owner's behalf.
2. If summarization is requested, use Medium and return the concise summary in `report` with the requested structured decision fields. Substantive architectural reasoning belongs in the relevant High skill.
3. Exact supplied-decision persistence is deterministic and needs no independent model call: `corinthos engine add-decision --root PROJECT --title TITLE --description TEXT`.
4. Python stores the record in project SQLite and maintains readable views. Do not treat an exported DECISIONS.md as a second writable decision database.

## Response and Manual Use

Return one JSON object with `status` (success, changes-needed or blocked) and Markdown prose in `report`, plus only the structured fields required by the request schema. Preserve explicit project/request identities and report provider usage only when available.

For manual use, save RESPONSE.json and run `corinthos engine result --root PROJECT --request REQUEST_ID --file RESPONSE.json`. Python validates and persists the result; editing exported Markdown never edits authoritative SQLite records.
