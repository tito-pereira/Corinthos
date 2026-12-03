---
date: 2026-12-03
status: queued
implementation: not-started
---

# Queued: valid empty graph queries during project analysis

## Scope and authority

The owner requested adding this confirmed import correction to the next implementation plans on2026-12-03. This authorizes planning only. Do not start implementation, change the installed engine, retry the retained project or publish source changes from this outline.

The SQL parser now works. A nonempty SQL graph can return no hits for the generic project-level query `project architecture dependencies`. Python already recognizes the pinned Graphify no-match outcome as a valid executed query, but agent skills demand successful query receipts without explaining this outcome. The analysis agent can therefore return blocked solely because retrieval found nothing, and Python then correctly refuses to publish a blocked report.

## Required correction

- Make the shared agent-facing action contract agree with Python: a verified `graph.query` receipt with status `no-matches` and exit4 is a completed search with zero hits, not by itself a reason to block. Preserve its actual status/output and provenance; do not relabel it as a matched result.
- Align affected bundled agent skills with that shared contract. The initial search found the wording in analyze-project, add-group, create-feature, create-steps-list, implement-feature, review-feature, guide-feature, codemaster, code-updater and docs-updater. Recheck callers/overrides when implementing; preserve unrelated workflow instructions and model potency.
- Give initial project analysis useful bounded, source-linked structural context when the generic query misses. Reuse existing graph capabilities for an overview or targeted fallback; do not hardcode healthcare terms, rebuild a valid graph unnecessarily, or require an extra manual Graphify stage.
- Preserve required action execution, request/project/run/worktree binding, generation/freshness checks and genuine tool-failure handling. The accepted no-hit result remains the exact pinned query outcome; other nonzero exits, malformed output, missing/stale receipts and extraction failures remain failures.
- Preserve legitimate agent-declared blockers. Do not force arbitrary blocked responses to success or disable validation to make imports appear complete.
- Keep imports recoverable. After the correction is delivered, Retry must reuse the retained project identity, authored context and valid graph generation. Preserve the fixed context filenames and analysis history; do not modify the source repository or execute its SQL/scripts during import.

## Acceptance evidence for the implementation

- A real nonempty SQL graph with a zero-hit generic query supplies unambiguous supported action outcomes and usable bounded context to analyze-project.
- Analysis/import boundary coverage exercises that no-hit path through the native-provider request contract, rather than only testing the Graphify wrapper or substituting an unconditional successful response.
- Shared instruction-contract coverage catches contradictory successful-only wording in affected skills. A valid no-hit outcome does not alone imply blocked; a genuine blocker still prevents publication.
- Negative cases retain rejection of stale/wrong-bound evidence, unexpected exit/output and actual extraction/query failures.
- Retry retains the same project and authored documents, reuses unchanged valid graph evidence and publishes analysis only after a genuinely successful response. Source changes still invalidate stale evidence.
- Verify normal source/package/manual-export delivery of changed instructions and their integrity metadata. A controlled owner-led Codex Retry can confirm live agent behavior after installation; automated plumbing tests alone do not establish that behavior.

## Evidence and boundaries

Source inspection at578f22d: engine/workflow.py:309-315 (generic query), core_tooling/graphify.py:242-272 (normalization), engine/workflow.py:531-539 (accepted no-hit receipt), blueprint/.agents/skills/analyze-project/SKILL.md:12 (ambiguous instruction), analysis.py (blocked response propagation). Production content matches published main643d99a.

The earlier SQL packaging work is delivered; this is a separate follow-up, not a proposal to reinstall the missing parser. Limited-analysis mode, new UI features and unrelated engine changes remain outside scope. No production code, skill, dependency, installed application, database or project state is changed by recording this plan.
