---
date: 2026-12-02
status: queued
implementation: not-started
---

# Queued: Graphify language support and import diagnostics

Historical scope: SQL packaging/preflight was delivered on2026-12-03 through PR24. The subsequently diagnosed no-hit query/agent-instruction correction is queued separately in [Import query outcomes](2026-12-03-queued-import-query-outcomes.md), with no implementation started for that follow-up.

## Scope and authority

The owner requested these recommendations be added to the next implementation batch on 2026-12-02, explicitly without starting them. This is a backlog outline, not an instruction to execute. The trigger was a SQL project import whose extraction skipped twelve SQL files because tree_sitter_sql was missing and then failed with an empty graph.

## Next batch

- Bundle a compatible SQL parser with the pinned Graphify runtime. Include it in the source dependency declaration and Windows artifact/hash manifest, and verify it in the actual packaged runtime. Do not repair protected installations through ad hoc pip commands.
- Check parser capabilities before extraction. Report the affected language, missing component and coverage limitation clearly; recognized code with a missing parser must not be reported as a repository containing no code.
- Preserve the recoverable import identity, description, repository binding, authored context and prior good analysis. Retry must use the same project and recheck capabilities.
- Distinguish project registration from structural-analysis completion in status/diagnostics. Consider an explicit limited-analysis mode in later design, with honest coverage metadata and no successful full-graph claim. The mode's default, allowed actions and UI/state contract remain undecided; this outline does not authorize silently bypassing required graph receipts.

## Existing ordering to preserve

Python import already provisions/registers the project, then analyze_project calls GraphService.ensure before preparing or dispatching the analysis request. A missing graph is built, a valid matching generation is reused, and an eligible stale generation is refreshed. Context preparation requires graph.ensure and graph.query evidence. Provider analysis, when requested, runs afterward; Python validates and publishes documentation.

No pre-existing graphify-out folder inside the source repository is required. Do not add a separate agent-run /graphify skill step: use the existing deterministic, project-bound graph service and cache. Preserve targeted source reads and user-authored context as supporting evidence.

Evidence inspected at source8245692: src/corinthos/projects.py:480; src/corinthos/analysis.py:58; src/corinthos/core_tooling/graphify.py:250; src/corinthos/engine/workflow.py:240; src/corinthos/resources/blueprint/.agents/skills/analyze-project/SKILL.md. Graphify0.9.102 declares SQL as an optional extra: https://github.com/Graphify-Labs/graphify/blob/v0.9.102/pyproject.toml#L110

## Future acceptance checks

- SQL-only import in the packaged Windows runtime produces meaningful structural evidence without executing SQL or repository scripts.
- Mixed-language extraction reports missing/partial coverage accurately; missing-parser, genuinely no-code and unexpected extraction failure remain distinct.
- Fresh import builds its graph; unchanged analysis reuses a verified generation; source changes invalidate stale evidence.
- Failure and Retry preserve identity and authored documents, and failed re-import retains the last good project.
- Any later limited-analysis design preserves cancellation, project binding and receipt validation; it cannot disguise extraction failures as complete analysis.

No production code, skill, dependency, installed application or database was changed for this plan. No extraction, tests, installation or provider call was run.
