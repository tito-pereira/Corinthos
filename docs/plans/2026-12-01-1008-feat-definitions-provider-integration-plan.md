---
title: Definitions and Provider Integration - Plan
type: feat
date: 2026-12-01
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-plan-bootstrap
execution: code
---

# Definitions and Provider Integration - Plan

## Goal Capsule

- Objective: Users select their local coding provider and preferred model tiers in Corinthos without constructing command lines, and can use projects only through a verified eligible paid account.
- Means: Shared Python provider services, vendor-owned native authentication and account-aware execution adapters, with a Definitions page (KTD1-KTD5).
- Authority: The owner authorized full implementation on 2026-12-01 after approving neutral first launch, remembered successful provider selection, fail-closed verification with a five-minute cache, and SQLite as the sole model-mapping authority. Other technical details remain implementation decisions within this contract.
- Execution profile: One implementation PR, dependency-ordered U1-U6. Codex is the only live/manual provider acceptance target. Other providers must not be presented as working merely because their names appear in the selector.
- Stop conditions: Preserve the repaired local installation, existing repositories/history and unrelated checkout changes. Do not invent subscription proof, model availability, usage percentages or unsupported vendor authentication.
- Delivery owner: The authorized implementation run completes code, verification, documentation, standalone export and delivery; this decision artifact records the agreed scope rather than execution progress.

---

## Product Contract

### Summary

Replace the provider configuration interface with Definitions, containing Language, Dark Mode and Providers. Provider selection discovers the installed tool, connects through its native account flow, displays available model choices and supported usage data, and governs access to project functions.

### Problem Frame

Current configuration requires a user-authored executable/argument vector and treats an executable's presence as availability. It has no account entitlement, model catalog or subscription-usage contract, and the engine's custom JSON protocol cannot consume an ordinary coding CLI directly.

### Requirements

**Definitions and discovery**

- R1. Definitions replaces the provider configuration entry, with no left-side settings tabs and exactly the three requested sections: Language blank, an on/off Dark Mode switch that changes no theme, and Providers.
- R2. The provider dropdown lists Claude, Codex, Gemini and Grok; each selection exposes its actual connection/support state. First launch has no preselected provider. After a successful connection, remember that provider as the preferred selection for later sessions, revalidating account eligibility before enabling project actions.
- R3. Corinthos automatically locates a supported local provider entry point, with a bottom-right Select Path control as manual fallback rather than a required setup step.
- R4. Authentication completes through the provider's own supported client/consent flow; Corinthos does not request passwords, import session tokens or scrape private account/history files.

**Account eligibility and models**

- R5. A verified account without an eligible paid subscription cannot enter Project pages or use Main project/work execution actions; those controls appear disabled with an explanation.
- R6. Definitions, connection recovery, Update, exit and already-owned operation status/cancellation remain accessible while project functions are locked.
- R7. Account authentication, paid eligibility, model capability and current usage permission are distinct observations; installed tools and API keys alone do not prove a subscription.
- R8. After connection, High, Medium and Low each have a model dropdown based on the selected account's reported usable catalog, with supported recommendations labeled `(recommended)` and manual choices retained.
- R9. Skills continue to declare logical Model Potency, while Python resolves and sends the corresponding concrete provider/model selection; selecting three different models is not required.

**Usage and verification**

- R10. A percentage bar beside the provider displays remaining reported subscription usage with its window/reset meaning; it must not claim to measure a universal remaining-token balance.
- R11. Verified unpaid accounts show no percentage bar, and absent/stale/malformed usage data never becomes an invented percentage.
- R12. Codex alone receives live/manual acceptance; no live Claude, Gemini or Grok tests, account probes or model calls are scheduled. Deterministic fixtures can verify their UI and shared contracts.
- R13. Switching provider/account or editing a tier cannot silently retarget already-admitted work or let a delayed response overwrite the current connection state.

### Key Flows and Acceptance Examples

- F1. User opens Definitions, selects a provider, discovers its native executable, completes native login and configures tiers; shared Python eligibility then enables project access (R1-R9).
- F2. An account switch invalidates old entitlement/catalog/usage observations before refresh, while owned work retains visible status/cancel controls (R6, R13).
- AE1. A found executable with no authenticated account leaves project actions disabled; selecting a folder is not normally required (R3-R7).
- AE2. A verified free account remains locked and has no usage bar; paid entitlement with exhausted allowance remains paid and blocks affected new model calls rather than being relabeled Free (R5-R7, R11).
- AE3. A paid account with one valid model may assign it to all tiers; the chosen model ID reaches the native adapter independently of the skill prose (R8-R9).
- AE4. A 5-hour window and a weekly window are shown as separate facts; null usage does not produce a 100% bar or authorize recovery (R10-R11).
- AE5. Late account/model responses from Codex cannot unlock a now-selected Gemini connection or alter its dropdowns (R13).

### Scope Boundaries

Language selection and functional theme changes are deferred. No hosted account service, billing purchase flow, automatic paid-usage top-up or new workflow orchestrator is introduced. Existing project/context/history ownership remains unchanged.

Listing four providers is in scope. Fully enabling a non-Codex account adapter requires its own supported native account/paid-model contract; unsupported capabilities remain visible as unverified, never silently approximated by a marketing model list. This is a material external dependency, not a claim that all four account integrations are established.

---

## Planning Contract

### Evidence and Technical Decisions

- KTD1. **Shared Python services own access decisions.** Extend the current named CLI/RPC/worker boundaries, preserving asynchronous operation ownership and 64 KiB transport bounds. UI disabling alone cannot enforce R5; native discovery/login must not block the serialized RPC connection. Current patterns: `providers.py`, `gui.py`, `gui_worker.py`, `application/service.py`, `engine/api.py`, `engine/workflow.py` and `runtime.py`, under `src/corinthos/`.
- KTD2. **Use Codex app-server through the selected native binary.** Installed public npm metadata is 0.167.0, whose matching schemas support managed authentication, account reads, model lists and usage reads. Negotiate supported capabilities for the actual selected executable; do not assume editor-bundled and npm binaries match. Avoid internal `chatgptAuthTokens` and obsolete Codex MCP-server integration. [Account protocol](https://raw.githubusercontent.com/openai/codex/rust-v0.167.0/codex-rs/app-server-protocol/src/protocol/v2/account.rs), [app-server](https://developers.openai.com/codex/app-server).
- KTD3. **Implement a real execution adapter, beyond connection UI.** The current `engine/provider.py` expects Corinthos JSON on stdin/stdout, while conversations use a separate readable-text path. Translate engine phases into vendor-owned thread/turn requests and validated result schemas, passing model/effort, worktree scope, instructions and cancellation explicitly. Preserve Ponytail/Graphify evidence, reports, owned subprocess cleanup and requested-versus-reported model telemetry; never parse terminal screens as authoritative results. Use the supported output-schema/turn contract for the chosen native version, and preserve the original goal/review/guide result semantics.
- KTD4. **SQLite is the sole model-mapping authority.** (session-settled: user-directed, 2026-12-01) Add preferred-provider identity, validated tier choices and bounded non-secret observation caches to the existing global `state/corinthos.sqlite3`. Provider clients retain credentials. Project AGENTS.md/CLAUDE.md retain authored context but their model mapping fields do not override Definitions. Resolution is: skill potency -> selected provider's SQLite tier -> explicit unsupported/unmapped result. Persist model IDs and optional reasoning effort separately. Python resolves concrete models rather than relying on prompt compliance.
- KTD5. **Account-bound observations, generation-bound operations.** Bind asynchronous results to provider, executable identity and connection/auth generation; use a vendor opaque account ID when supplied. Codex account/read does not guarantee such an ID, so email is not an immutable identity: discard old account caches on every auth change, retain a connection nonce, and revalidate provider-default model preferences on reconnection. Freeze the effective provider/account context/model choices per admitted run, and recheck before subsequent model dispatch. An ordinary local Disconnect stops Corinthos's connection without silently logging other native clients out. [Account schema](https://raw.githubusercontent.com/openai/codex/rust-v0.167.0/codex-rs/app-server-protocol/schema/typescript/v2/Account.ts).
- KTD6. **Quota permission and visualization are separate.** Respect Codex `ordinaryUsageAllowed`; false blocks new ordinary model work, and null must not be treated as recovered permission based on percentages/reset times. Show relevant primary/secondary windows without summing them. A compact header can show the lowest remaining applicable window with details identifying each window; never mix unrelated model buckets. Preserve unknown reset times, source/freshness and sparse-notification semantics. [Rate-limit response](https://raw.githubusercontent.com/openai/codex/rust-v0.167.0/codex-rs/app-server-protocol/schema/typescript/v2/GetAccountRateLimitsResponse.ts), [window schema](https://raw.githubusercontent.com/openai/codex/rust-v0.167.0/codex-rs/app-server-protocol/schema/typescript/v2/RateLimitWindow.ts).
- KTD7. **Recommendations use the live catalog and a small versioned policy.** Rank known supported model families for capability/balance/speed, validating separate reasoning effort against advertised options. For an unfamiliar catalog, prefer an available provider default without claiming an unverified performance ranking. Preserve valid manual selections and mark removed selections invalid instead of silently substituting another paid model. [Pinned model protocol](https://raw.githubusercontent.com/openai/codex/rust-v0.167.0/codex-rs/app-server-protocol/src/protocol/v2/model.rs).
- KTD8. **Separate provider contracts.** Codex has a researched native integration path. Claude documents native auth status JSON and post-response statusline quota windows, but those do not establish an interchangeable paid-account API; its credential-use restrictions preclude building a third-party Claude.ai token broker. Gemini documents free/paid quota classes, and Grok has a native Build CLI; neither's product page alone proves a machine-readable consumer entitlement contract. Use supported unmodified native-client flows and enable each capability only after its contract is established. [Claude CLI](https://code.claude.com/docs/en/cli-reference), [Claude statusline](https://code.claude.com/docs/en/statusline), [credential boundary](https://code.claude.com/docs/en/legal-and-compliance), [Gemini quotas](https://geminicli.com/docs/resources/quota-and-pricing/), [Grok CLI](https://docs.grok.com/build/cli/reference).

### Approved Defaults and Implementation Policy

- Unknown or stale entitlement fails closed for new project access, with an explicit verification-unavailable state; it is never called Free. The owner approved a five-minute verification cache and refresh before execution if expired. Definitions, reconnect, Update, owned-operation status and cancellation remain available.
- Eligible plan classification is explicit and versioned: known subscription plans with native CLI access can qualify; unknown future/education/organization classifications require supported eligibility evidence rather than assuming every non-Free value is paid. API-key/credit billing is not subscription proof. [Codex plan schema](https://raw.githubusercontent.com/openai/codex/rust-v0.167.0/codex-rs/app-server-protocol/schema/typescript/PlanType.ts), [current product access](https://developers.openai.com/codex/pricing).
- Definitions is a global page with a Back action and no left navigation inside it; Main/Project retain their existing layout. The inert Dark Mode switch need not persist across restarts in this batch.
- Account metadata failure preserves all project data. No new billable dispatch follows known entitlement loss; already-running work remains owned, observable and cancellable, with checkpoint/interrupt at a safe boundary.

### Directional Technical Design

The following sketches communicate boundaries, not implementation signatures.

```mermaid
flowchart TB
  Definitions[Definitions page] --> RPC[Bounded native bridge / async operations]
  RPC --> Provider[Python provider service]
  Provider --> Native[Owned vendor native client]
  Native --> Account[Provider account / catalog / limits]
  Provider --> Settings[Global SQLite preferences and observations]
  Engine[CLI / GUI workers / engine] --> Gate[Shared eligibility and dispatch checks]
  Gate --> Provider
  Gate --> Tier[Python potency resolver]
  Tier --> Adapter[Engine and conversation adapter]
  Adapter --> Native
```

```mermaid
sequenceDiagram
  participant U as User
  participant D as Definitions
  participant P as Python service
  participant C as Native provider
  U->>D: Select provider / Connect
  D->>P: Begin owned connection operation
  P->>C: Discover, initialize, use native login
  C-->>U: Provider-owned consent if needed
  C-->>P: Account and capability observations
  P->>C: Read catalog and supported limits
  P-->>D: Generation-bound settings snapshot
  D-->>U: Plan, tier dropdowns, honest usage state
  U->>P: Start selected project work
  P->>P: Revalidate eligibility and resolve model
  P->>C: Scoped owned turn with concrete model
```

| Observation | Project access | Model execution | Definitions/maintenance |
| --- | --- | --- | --- |
| Missing tool or signed out | Locked | Blocked | Available |
| Verified free/ineligible plan | Locked | Blocked | Available; no usage bar |
| Entitlement unknown/stale | Locked | Blocked pending refresh | Available; distinct explanation |
| Verified paid; catalog/mapping invalid | Available | Blocked until corrected | Available |
| Verified paid; allowance unavailable | Available | Native permission governs; never infer recovery | Available; usage unavailable |
| Verified paid; provider says limited | Available | Affected new calls blocked | Available; known windows/reset |
| Verified paid and execution eligible | Available | Uses captured validated model | Available |

### System-Wide Impact

R5 intentionally changes previously provider-free Create/Resume/static-import behavior. Enforce it at public application/CLI admission and before provider dispatch, including managed conversations, legacy execution and direct engine commands; raw command JSON must not bypass subscription policy. Define lower-level library/provisioning functions as internal implementation, not a supported bypass.

Agent-facing read/refresh/model-setting operations share Python validation with the GUI. Credentials, purchases, browser consent, MFA and account selection remain human-owned. Preserve status/cancel access outside locked Project pages and existing Update/runtime leases. Provider settings do not belong in repository context or project Graphify caches.

---

## Implementation Units

### U1. Provider settings and typed capability state

- Goal: Persist non-secret preferences and represent installation/authentication/eligibility/catalog/usage separately (R2, R7-R9, R11, R13; KTD4-KTD5).
- Files: proposed `src/corinthos/provider_settings.py`, `src/corinthos/provider_service.py`; existing `projects.py`, `providers.py`, `user_state.py`, `model_potency.py`; new `tests/test_provider_settings.py`, `tests/test_provider_state.py`, existing `tests/test_model_potency.py`.
- Approach: Additive catalog migration; preserve current custom provider vectors as legacy configuration, without treating them as authenticated subscription connectors. Begin without a preferred provider; remember a successful connection and restore its selection without treating the preference as fresh account proof. SQLite tier choices are authoritative over project Markdown.
- Tests: Fresh/old catalogs retain projects; first launch has no provider preference; successful connection preference survives restart; no credentials appear in records; account changes clear cached proofs; manual mappings survive valid refresh; project Markdown cannot override SQLite tiers; one model fills all tiers; unknown model/plan values remain explicit.
- Verification: Read-back preferences and effective model snapshots match the selected provider generation without modifying authored instructions.

### U2. Automatic native discovery and owned connection lifecycle

- Dependencies: U1.
- Goal: Discover supported local tools and provide native connection/recovery without shell-command setup (R3-R4, R6, R13; KTD1-KTD2, KTD5, KTD8).
- Files: proposed `src/corinthos/provider_discovery.py` and `src/corinthos/provider_adapters/{codex,claude,gemini,grok}.py`; existing `providers.py`, `gui.py`, `gui_worker.py`, `application/service.py`, `application/sidecar.py`, `cli.py`; new `tests/test_provider_discovery.py`, `tests/test_provider_connections.py`.
- Approach: Search bounded PATH/known installation locations; resolve official npm/native mappings, including the actual Codex `.exe`, rather than executing `.cmd`/PowerShell wrappers. Return asynchronous operations for login/discovery/catalog refresh.
- Tests: Native/npm paths, spaces, absent tools, invalid/manual path cancellation and multiple versions; no project-folder executables chosen implicitly; disconnect/reconnect, timeout and late old-generation completion preserve the current selection; no model invocation used as a login probe.
- Verification: Each requested provider has an implemented connection backed by a verified supported contract and deterministic protocol fixtures. Unestablished non-Codex contracts block their activation and full delivery; visible unavailable entries do not satisfy the connection outcome. No live probes are required for those providers.

### U3. Account-aware catalog, recommendations and usage

- Dependencies: U1-U2.
- Goal: Populate account-valid tier dropdowns and reported usage observations (R7-R11; KTD5-KTD8).
- Files: provider service/adapters from U1-U2; new `src/corinthos/provider_models.py`; `model_potency.py`; new `tests/test_provider_models.py`, `tests/test_provider_quotas.py`.
- Approach: Establish each provider's supported account/model/limit contracts before implementing its normalization; the unestablished Claude, Gemini and Grok contracts remain blocking dependencies. Use paginated catalogs and generation-bound sparse notifications where supported, revalidate choices after account changes, and never synthesize an unavailable model or paid proof.
- Tests: Partial/null catalog fields, pagination, retired/hidden models, invalid effort, preserved manual choices; five-hour/weekly windows, unrelated buckets, missing resets, malformed percentages, unpaid no-bar, stale observations and null ordinary-usage permission never granting inferred recovery.
- Verification: UI DTOs contain canonical model IDs, recommendation labels, entitlement reason and honest window/freshness fields without secrets.

### U4. Real provider execution and shared paid-access checks

- Dependencies: U1-U3.
- Goal: Execute through the selected native provider/model and enforce eligibility across supported entry points (R5-R9, R13; KTD1-KTD5).
- Files: `src/corinthos/engine/provider.py`, `engine/api.py`, `engine/workflow.py`, `runtime.py`, `gui.py`, `gui_worker.py`, `application/service.py`, `cli.py`; the Codex, Claude, Gemini and Grok adapter modules named in U2; new `tests/test_provider_admission.py`, `tests/test_codex_adapter.py`, `tests/test_provider_adapters.py`; existing engine/provider/runtime/managed-GUI tests.
- Approach: Characterize the current JSON and plaintext contracts before changing dispatch. Implement phase/result translation, model propagation and cancellation/reaping for all four adapters, using Codex app-server for the researched Codex path. Gate each other adapter's implementation and activation on its supported contract validation rather than inventing endpoints or reusing Codex assumptions. Apply shared admission before queueing, refresh required proof before actual model calls, and keep skill execution/report semantics unchanged.
- Tests: Direct CLI/RPC/raw-command attempts cannot bypass the gate; create/resume/import/conversation/execute are denied consistently; status/cancel/update remain usable. Model IDs and effort reach the owned turn; malformed output/native rejection remains a retained failure; settings/account changes cannot retarget active runs; reauth failures preserve attempts and artifacts.
- Verification: Each of the four adapters passes controlled protocol fixtures for a managed attempt and a conversation using the effective model, with source/worktree and action-receipt bindings retained; unsupported contract states are explicit blockers rather than successful fixture substitutes. Only Codex receives live/manual acceptance.

### U5. Definitions page and native bridge integration

- Dependencies: U1-U4.
- Goal: Deliver the requested layout and account-aware UI (R1-R3, R5-R6, R8, R10-R13).
- Files: `apps/desktop/src/App.tsx`, `bridge.ts`, stylesheet; new `Definitions.tsx`, `Definitions.test.tsx`; existing App/bridge tests; `apps/desktop/src-tauri/src/workspace.rs`, `desktop.rs`, native picker/capability files as required.
- Approach: Replace provider command-vector editing with the three sections and provider connection controls. Add a native executable picker for Select Path; the current project-directory picker is insufficient. Keep the existing backend-generation/dialog ownership patterns and bounded async transport.
- Tests: Blank Language and inert Dark Mode; all four labels; neutral first launch and remembered provider selection after successful connection; discovered path needs no user input; manual picker cancel; paid/free/unknown and rate-limited views; per-tier recommendation label/payload distinction; stale provider responses; disabled navigation cannot be reached through retained route state; cancellation remains visible outside a newly locked Project page.
- Verification: Frontend/native contracts agree on new operations and capability state; existing Main/Project/Update interactions retain their behavior except the explicit R5 access change.

### U6. Codex acceptance, documentation and manual distribution

- Dependencies: U1-U5.
- Goal: Verify end-to-end account/model behavior and preserve the standalone engine (R9, R12-R13).
- Files: `tests/test_internal_engine_export.py`, `tools/export_internal_engine.py`, provider/sidecar/native regression tests; `docs/gui.md`, `docs/backend.md`, `docs/internal-engine.md`, `docs/managed-projects.md`; new dated verification record.
- Approach: Export required provider services without desktop-module imports. Document scope/support and account state semantics, including non-Codex activation limits and public CLI changes.
- Tests: Standalone imports, settings resolution and execution gate work without GUI modules; existing task/report/checkpoint histories survive; selected Codex model reaches a real manually authorized task. User manually checks discovery/login/plan/catalog/quota, account switch/restart and blocked recovery. Skip all other providers' live/manual checks.
- Verification: Distinguish deterministic fixture proof, actual Codex acceptance, owner visual observations and unverified provider behavior. No billable test is run without the user's implementation-stage task authorization.

---

## Verification Contract

| Boundary | Planned proof | Units |
| --- | --- | --- |
| Settings/model precedence | Named Python tests above; SQLite-only model selection with no authored-context overwrite | U1, U3 |
| Discovery/auth and stale responses | Safe native-path and protocol fixtures, human-only login boundary | U2, U5 |
| Four-provider completion | Supported account/entitlement/catalog contracts and implemented adapters for Claude, Codex, Gemini and Grok; unavailable selector entries are not completion evidence | U2-U4, U6 |
| Paid access and actual model dispatch | Public CLI/RPC/worker bypass cases plus controlled managed/conversation turns | U4 |
| Usage display | Null/multiple-window/free/stale fixtures; provider permission separate from bars | U3, U5 |
| Desktop transport | Frontend tests/build and affected Rust allowlist/picker tests | U5 |
| Regression/distribution | Full `pytest`, Ruff lint/format, frontend `npm test` and `npm run build`, curated export smoke | U6 |
| Live acceptance | Codex only, with observed account/model/usage behavior and explicit task scope | U6 |

No tests, account requests, model calls or production changes were performed while producing the original plan. The owner subsequently authorized implementation with the decisions recorded above. The owner's standing preference assigns visual review to the owner; automated functional checks and Codex-only live/manual acceptance remain required. No automated browser/native visual acceptance gate is added.

## Definition of Done

Definitions and all requested placeholder controls exist; provider setup requires no routine path/argument editing. Claude, Codex, Gemini and Grok each have the requested account-aware connection, paid eligibility, catalog, model resolution and execution behavior through shared backend rules, with usage displayed only when its supported contract supplies it. Required deterministic evidence covers every adapter, while live/manual acceptance remains Codex-only under R12. Documentation/manual export are current and abandoned attempts are removed. A missing supported provider contract blocks full delivery; visible unavailable entries and passing mocked UI tests cannot substitute for the requested functionality. A Codex-first functional release requires a separate owner-approved scope change.

### Deferred / Open Questions

- Blocking dependency for full delivery: establish the supported native paid-entitlement and account/catalog contracts for Claude, Gemini and Grok before claiming their account-aware integrations, and establish usage reporting contracts or explicit unsupported-usage states. Selector/shared UI work can proceed independently, but the original four-provider functional scope remains unfulfilled until the required connections and execution are implemented. No reverse-engineered subscription-token endpoint or manual paid checkbox is an acceptable shortcut. Codex-first delivery is an optional proposal, not an approved narrowing.
- Owner decisions now settled: no provider is preselected on first launch; a successful connection becomes the remembered preferred provider; unknown/stale verification locks new project access with a five-minute cache; only SQLite provider/model defaults control concrete model routing. No Codex-first scope narrowing is inferred. Organizational-plan classification must still rely on supported native eligibility evidence.
