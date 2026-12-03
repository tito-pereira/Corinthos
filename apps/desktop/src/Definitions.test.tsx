// SPDX-License-Identifier: MPL-2.0
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Definitions } from "./Definitions";
import type { ProviderSettingsSnapshot } from "./bridge";

let host: HTMLDivElement,root:Root;
const environment=globalThis as typeof globalThis & {IS_REACT_ACT_ENVIRONMENT:boolean};
function snapshot():ProviderSettingsSnapshot {
  return {preferred_provider:"codex",selected_provider:"codex",generation:"generation",providers:[{provider:"codex",installed:true,entrypoint:"C:/Tools/codex.exe",error:null}],account:{project_access:true,state:"paid",reason:"Paid account verified",provider:"codex",generation:"generation",checked_at:100,expires_at:400,plan:"pro"},project_access:true,execution_allowed:true,models:[{id:"canonical-model",label:"Model label",reasoning_efforts:[],default_effort:null,is_default:true}],tiers:{High:{model:"canonical-model",reasoning_effort:null,recommended_model:"canonical-model"},Medium:{model:"canonical-model",reasoning_effort:null,recommended_model:"canonical-model"},Low:{model:"canonical-model",reasoning_effort:null,recommended_model:"canonical-model"}},usage:[]};
}
function props() {return {settings:null as ProviderSettingsSnapshot|null,provider:"",ready:true,saving:false,darkMode:false,onDarkMode:vi.fn(),onSelect:vi.fn(),onConnect:vi.fn(),onRefresh:vi.fn(),onDisconnect:vi.fn(),onSelectPath:vi.fn(),onCancel:vi.fn(),onModel:vi.fn(),onBack:vi.fn()};}
beforeEach(()=>{environment.IS_REACT_ACT_ENVIRONMENT=true;host=document.createElement("div");document.body.append(host);root=createRoot(host);});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();environment.IS_REACT_ACT_ENVIRONMENT=false;});
async function render(value:ReturnType<typeof props>){await act(async()=>root.render(<Definitions {...value}/>));}

describe("Definitions controls",()=>{
  it("starts neutral, lists four providers, leaves Language blank and emits the dark-mode choice",async()=>{
    const value=props();await render(value);
    expect(host.querySelector<HTMLSelectElement>("#definition-provider")?.value).toBe("");
    expect(Array.from(host.querySelectorAll("#definition-provider option")).map(option=>option.textContent)).toEqual(["Select provider","Claude","Codex","Gemini","Grok"]);
    expect(host.querySelector("[aria-labelledby=language-title]")?.querySelector("input,select")).toBeNull();
    const toggle=host.querySelector<HTMLInputElement>("[role=switch]")!;
    expect(toggle.checked).toBe(false);
    await act(async()=>toggle.click());
    expect(value.onDarkMode).toHaveBeenCalledWith(true);
    await render({...value,darkMode:true});
    expect(toggle.checked).toBe(true);
    expect(value.onConnect).not.toHaveBeenCalled();
  });
  it("uses canonical model values while marking account-supported recommendations",async()=>{
    const value={...props(),settings:snapshot(),provider:"codex"};await render(value);
    const select=host.querySelector<HTMLSelectElement>("select[aria-label='High model']")!;
    expect(select.options[1].textContent).toBe("Model label (recommended)");
    expect(select.options[1].value).toBe("canonical-model");
    await act(async()=>select.dispatchEvent(new Event("change",{bubbles:true})));
    expect(value.onModel).toHaveBeenCalledWith("High","canonical-model");
    expect(host.textContent).toContain("Usage unavailable");expect(host.querySelector("progress")).toBeNull();
  });
  it("shows separate reported windows and hides all bars for an unpaid account",async()=>{
    const settings=snapshot();settings.usage=[{label:"Five hours",used_percent:20,remaining_percent:80,window_minutes:300,resets_at:null,model_id:null},{label:"Weekly",used_percent:50,remaining_percent:50,window_minutes:10080,resets_at:null,model_id:null}];
    await render({...props(),settings,provider:"codex"});
    expect(Array.from(host.querySelectorAll("progress")).map(item=>item.value)).toEqual([80,50]);
    await render({...props(),provider:"codex",settings:{...settings,project_access:false,account:{...settings.account,project_access:false,state:"ineligible"}}});
    expect(host.querySelector("progress")).toBeNull();
  });
  it("keeps Select Path and connection cancellation independent of model work",async()=>{
    const value={...props(),settings:snapshot(),provider:"codex"};await render(value);
    const path=Array.from(host.querySelectorAll("button")).find(button=>button.textContent==="Select Path")!;
    await act(async()=>path.click());expect(value.onSelectPath).toHaveBeenCalledOnce();
    const operation={operation_id:"op",kind:"provider" as const,status:"RUNNING" as const,phase:"Complete native sign-in",project:null,run:null};
    await act(async()=>root.render(<Definitions {...value} operation={operation}/>));
    const cancel=Array.from(host.querySelectorAll("button")).find(button=>button.textContent==="Cancel connection")!;
    await act(async()=>cancel.click());expect(value.onCancel).toHaveBeenCalledOnce();
  });
});
