---
date: 2026-12-02
status: queued
approval: approved
approved_on: 2026-12-02
implementation: not-started
---

# Queued: approved project repository modes

## Approved scope

The owner approved the complete repository-mode design on 2026-12-02 for the next implementation batch, explicitly as planning rather than immediate execution. Keep one task/orchestrator/codemaster engine and vary its permitted completion action. Repo Collaborator publishes one pull request per orchestrator/group, containing that group's final accepted changes; the earlier combined-PR ambiguity is resolved to the per-group approach presented in the final recommendation. No implementation has started.

| Mode | Approved completion after validation |
| --- | --- |
| Repo Owner | User-authorized integration of the tested candidate into the verified GitHub base, respecting effective permissions and repository rules. Prefer merging the tested PR through GitHub rather than bypassing required PR/check rules with a direct push. |
| Repo Collaborator | Publish one group branch/fork pull request per orchestrator/group and stop at awaiting-maintainer. Never advance upstream main through Corinthos, even if the account's GitHub role technically allows it. |
| No Repo | Integrate the exact tested candidate into a real local main branch in the managed Repo Simulation source. No GitHub remote, push or PR. |

## Identity, policy and permission

- Store a per-project publication policy, source kind/path, GitHub repository/account IDs, target base and last verified capability metadata in SQLite. Separate project policy from effective GitHub permissions: a user-selected label cannot grant access. Changing policy/account/source must not silently retarget admitted work.
- Reuse a supported GitHub CLI connection or native authentication flow, independent of the AI-provider account. Verify the signed-in identity, bound repository and effective permissions before publication/merge. Owner/Collaborator are Corinthos publication policies rather than assertions of legal ownership: Owner allows only effective GitHub-authorized main integration with user authorization, while Collaborator deliberately restricts the core to PR publication. Record factual personal ownership or organization roles separately. Branch protection, required reviews/checks, token scope and permissions still apply.
- Preserve the owner's explicit user authorization requirement for remote main integration. Authorization must refer to the tested project/repository/base/candidate. Revalidate changed heads/base before any final action; do not bypass protections or force-push main.
- Python owns publication decisions and remote commands; Markdown skills consume and explain the bound mode. Do not rely on skill prose as a security boundary. Workers with ambient Git/gh/MCP credentials can bypass a Python dispatcher, so strong publication restriction requires a real credential/execution boundary. Keep publishing credentials out of SQLite/Markdown and out of worker requests. Do not claim that the current native-provider environment already provides this isolation.

## Shared execution and separate completion

Keep the existing task/attempt loop, isolated group branches/worktrees, checks, candidate generation and codemaster assessment. Capture each parallel cohort's source base; group work must not silently consume another group's unfinished changes. Codemaster serially tests exact integration candidates against current main/baseline. Local tests and GitHub checks remain separate evidence.

Replace the overloaded publish boolean with explicit completion strategies: owner remote merge, collaborator PR-only, local baseline integration, and retained validate-only behavior where needed. A collaborator submission is PR-published/awaiting-maintainer, not merged. Track validated, awaiting user authorization, PR pending, merged remotely, integrated locally, blocked and failed distinctly, and expose them in GUI/CLI.

For PR-only mode, test the actual published branch and its proposed merge with the selected base. Publish only that orchestrator/group's accepted changes, not an accumulated scratch branch containing other independent groups. If direct upstream branch writes are unavailable, use a permitted user-owned fork; if neither destination is available, retain the tested candidate and report publication blocked.

## No Repo: local Git, no GitHub

Use a real local Git repository at projects/<id>/agents/Repo Simulation/ as the single authoritative source. Keep its .git metadata, local main and isolated group/integration worktrees. After checks, codemaster advances local main to the exact tested commit rather than copying/replacing the whole directory, keeping the canonical checked-out files/index consistent with that commit and refusing unaccounted local changes. Updating only a checked-out branch reference is insufficient. Git does not require GitHub, and existing source restrictions are application layout rules.

Add an explicit managed-local source kind and permit only its project-ID-bound owned directory. Do not remove the general external-source rule or allow writing the protected installed engine. Update both catalog validation and runtime source/project nesting checks, plus source-root consumers, graph binding, worktree ownership, admission and exports. Keep the fixed five context filenames and put dynamic source artifacts under agents/.

Run the configured project checks locally. This does not claim that every hosted GitHub Actions runner, matrix, secret or service has been reproduced. No Repo removes GitHub requirements, not the existing AI-provider/model admission requirements for agent execution.

## Trash and restore implications

Retain No Repo's canonical source, Git objects, baseline, histories, context and worktrees through Trash; purge that managed source only on explicit Permanent Delete. Unlike connected projects, this can be the only source copy, so the deletion UI must describe that scope.

Use logical Trash: keep the managed project directory at its stable physical path and mark it trashed in the catalog, excluding it from active selection/execution and freeing its Atlas slot. This approved storage decision avoids breaking stored roots and absolute Git worktree pointers and supersedes earlier physical-move proposals. It is not yet implemented.

No Repo restoration uses retained local source and keeps tasks stopped; no GitHub Maintain/Update prompt applies. GitHub-connected projects keep the separately approved Maintain/Update design. Mode changes and connecting a local-only project to GitHub require explicit migration/source binding, not a setting flip that moves or replaces code silently.

## Current evidence and change boundaries

Read-only inspection at source8245692: engine/integration.py currently publishes group PRs and directly pushes tested candidates to remote main when publish=True; publish=False validates but does not advance local main, and can still fetch an existing remote. Core files: src/corinthos/engine/integration.py:244,310,532,580; src/corinthos/engine/api.py:34; src/corinthos/gui.py:1226; src/corinthos/projects.py:194; src/corinthos/runtime.py:302; src/corinthos/engine/store.py:79. The bundled codemaster skill explicitly describes local as validate-only. PR-only/local-integration are real extensions, not existing switches.

Primary sources checked2026-12-02: GitHub permissions https://docs.github.com/en/rest/collaborators/collaborators#get-repository-permissions-for-a-user ; roles https://docs.github.com/en/organizations/managing-user-access-to-your-organizations-repositories/managing-repository-roles/repository-roles-for-an-organization ; rulesets https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets ; fork PRs https://docs.github.com/en/pull-requests/how-tos/create-pull-requests/creating-a-pull-request-from-a-fork ; native CLI login https://cli.github.com/manual/gh_auth_login .

Future verification: denied/revoked access, collaborator cannot publish main through core paths, stale candidate/base, PR remains pending until remote merge, private/fork publication limits, local baseline advancement without network, managed-source containment, local checks versus hosted checks, Trash retention/restoration/purge, credential boundary and safe policy transitions. No code, skills, runtime, dependencies or databases changed. No tests, extraction, provider call, GitHub login or Git publication was performed.
