# Providers and Definitions

Open **Definitions** to connect Claude, Codex, Gemini or Grok. First launch has no selected provider. A successful connection becomes the preferred selection for later sessions; remembering it does not replace account verification.

Corinthos discovers installed native clients and public npm entrypoints. **Select Path** is a fallback for an installation it cannot find. JavaScript clients require Node.js. Shell command wrappers are not executed. Sign-in remains in the provider's own client/browser flow; Corinthos does not collect passwords or copy credentials.

Definitions also contains a blank Language section and an inert Dark Mode switch. There is no settings sidebar. Main and Project retain their existing navigation.

## Accounts and access

A current eligible paid subscription enables project access. Free, signed-out, unsupported and unverifiable account states stay distinct. Verification expires after five minutes and refreshes before new work; a failed refresh locks new project access. Definitions, reconnect, Update, owned-operation status and cancellation remain available. Existing project data and reports are preserved.

API-key billing alone does not establish a subscription. Unknown plan names remain unverified. A paid account with exhausted allowance remains paid, while affected new model calls are blocked. A missing model catalog does not erase otherwise valid account proof; model execution still requires a valid selection.

## Models

Choose High, Medium and Low from the connected account's available models. Recommendations are labeled `(recommended)`. More than one tier may use the same model, and unfamiliar catalogs use the provider default without an invented capability ranking.

The global `state/corinthos.sqlite3` settings are the sole authority for concrete model selection. Skills retain logical `Model Potency:` declarations. Project AGENTS.md/CLAUDE.md content remains context; their model mapping fields do not override Definitions. Python sends the selected model and any separately supported reasoning effort to the native client.

Admitted work keeps its provider, account connection and model choices. Changes cannot silently retarget queued or running work; a conflicting subsequent dispatch stops with a retained error.

## Usage

Bars show reported subscription allowance windows, not a universal token balance. Windows and model buckets remain separate. Free accounts have no bar. Missing percentages, resets or quota interfaces remain unavailable rather than becoming 100%. Claude's initial allowance and Gemini's subscription quota may be unavailable even when account/model connection succeeds. Native per-turn token measurements remain separate from subscription percentages.

## CLI

The full installation exposes the same settings and validation:

```text
corinthos provider settings
corinthos provider connect codex
corinthos provider operation OPERATION_ID
corinthos provider refresh codex
corinthos provider model codex High MODEL_ID
corinthos provider disconnect
corinthos engine run --root PROJECT --group GROUP_ID --provider codex
```

Connect/refresh return owned operation IDs so consent and network waits do not occupy the GUI bridge. Disconnect stops Corinthos's connection without logging other native clients out. A separate manual engine copy uses the same per-user settings and vendor-installed clients; no credentials or provider state are included in its export.

## Compatibility and evidence

Provider versions must advertise the native interfaces used here. Codex uses app-server account/catalog/allowance methods and native execution; Claude uses streaming initialization and headless structured results; Gemini uses advertised native ACP account inspection and tasks; Grok uses native ACP account/catalog/billing and headless tasks. Unsupported capabilities remain explicit.

Controlled native-process fixtures verify all four adapters. Live acceptance is Codex-only; passing fixtures does not establish a real Claude, Gemini or Grok account. Desktop and backend operation details live in the [main Corinthos repository](https://github.com/tito-pereira/Corinthos).
