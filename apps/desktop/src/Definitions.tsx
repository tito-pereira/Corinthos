// SPDX-License-Identifier: MPL-2.0
import { useState } from "react";
import type { GuiOperation, ModelTier, ProviderSettingsSnapshot } from "./bridge";

const names: Record<string,string> = {claude:"Claude",codex:"Codex",gemini:"Gemini",grok:"Grok"};
const tiers: ModelTier[] = ["High","Medium","Low"];

interface DefinitionsProps {
  settings: ProviderSettingsSnapshot | null; provider: string; ready: boolean;
  operation?: GuiOperation; saving: boolean; error?: string;
  onSelect: (provider: string) => void; onConnect: () => void; onRefresh: () => void;
  onDisconnect: () => void; onSelectPath: () => void; onCancel: () => void;
  onModel: (tier: ModelTier, model: string) => void; onBack: () => void; onUpdate: () => void;
}

export function Definitions({settings,provider,ready,operation,saving,error,onSelect,onConnect,onRefresh,onDisconnect,onSelectPath,onCancel,onModel,onBack,onUpdate}: DefinitionsProps) {
  const [darkMode,setDarkMode] = useState(false);
  const current = settings?.selected_provider === provider ? settings : null;
  const pending = operation?.status === "STARTING" || operation?.status === "RUNNING";
  const modelSettings = current && (current.account.state === "paid" || current.account.state === "ineligible") ? current : null;
  const installed = settings?.providers.find(item=>item.provider===provider);
  return <section className="definitions" aria-labelledby="definitions-title">
    <header className="definitions-header"><button onClick={onBack}>Back</button><h1 id="definitions-title">Definitions</h1><button onClick={onUpdate}>Update</button></header>
    {error && <p role="alert">{error}</p>}
    <section className="definition-section" aria-labelledby="language-title"><h2 id="language-title">Language</h2></section>
    <section className="definition-section dark-mode-option" aria-labelledby="dark-mode-title"><h2 id="dark-mode-title">Dark Mode</h2><label><input role="switch" type="checkbox" aria-label="Dark Mode" checked={darkMode} onChange={event=>setDarkMode(event.target.checked)}/><span>{darkMode?"On":"Off"}</span></label></section>
    <section className="definition-section provider-definition" aria-labelledby="providers-title">
      <h2 id="providers-title">Providers</h2>
      <div className="provider-heading"><label htmlFor="definition-provider">Provider</label><select id="definition-provider" value={provider} disabled={!ready} onChange={event=>onSelect(event.target.value)}><option value="">Select provider</option>{Object.entries(names).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select>
      {current?.project_access && current.usage.filter(window=>window.remaining_percent!==null).map((window,index)=><div className="provider-usage" key={`${window.label}-${index}`}><label htmlFor={`usage-${index}`}>{window.label}{window.model_id?` · ${window.model_id}`:""} · {Math.round(window.remaining_percent!)}% remaining</label><progress id={`usage-${index}`} max={100} value={window.remaining_percent!}/><small>{window.window_minutes?`${window.window_minutes} minute window`:"Reported usage window"}{window.resets_at?` · resets ${new Date(window.resets_at*1000).toLocaleString()}`:" · reset unavailable"}</small></div>)}
      </div>
      {provider && <p className="provider-connection-status" role="status">{current?.account.reason || (installed?.installed ? "Provider found. Connect to verify your account." : installed?.error || "Provider not found. Install it or use Select Path.")}{current?.account.plan?` Plan: ${current.account.plan}.`:""}</p>}
      {current?.project_access && current.usage.every(window=>window.remaining_percent===null) && <p className="destination">Usage unavailable</p>}
      {current?.project_access && !current.execution_allowed && <p className="destination">Provider allowance is exhausted or unavailable. Refresh before starting work.</p>}
      <div className="button-row provider-controls"><button disabled={!ready || !provider || pending} onClick={onConnect}>Connect</button><button disabled={!ready || !provider || pending} onClick={onRefresh}>Refresh</button><button disabled={!ready || !current || pending} onClick={onDisconnect}>Disconnect</button></div>
      {operation && <div className="provider-operation" role="status"><p>{operation.phase}{operation.error?` · ${operation.error}`:""}</p>{pending && <button onClick={onCancel}>Cancel connection</button>}</div>}
      {modelSettings && <div className="model-tiers">{tiers.map(tier=>{
        const selected = modelSettings.tiers[tier].model;
        const missing = selected && !modelSettings.models.some(model=>model.id===selected);
        return <label key={tier}>{tier}<select aria-label={`${tier} model`} value={selected || ""} disabled={!ready || pending || saving || !modelSettings.models.length} onChange={event=>onModel(tier,event.target.value)}><option value="" disabled>Select model</option>{missing && selected && <option value={selected} disabled>{selected} (unavailable)</option>}{modelSettings.models.map(model=><option key={model.id} value={model.id}>{model.label}{modelSettings.tiers[tier].recommended_model===model.id?" (recommended)":""}</option>)}</select>{missing && <small>Select an available model before starting work.</small>}</label>;
      })}</div>}
      <div className="definition-path"><button disabled={!ready || !provider || pending} onClick={onSelectPath}>Select Path</button></div>
    </section>
  </section>;
}
