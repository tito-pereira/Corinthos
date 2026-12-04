// SPDX-License-Identifier: MPL-2.0
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { bridge, type ProviderSettingsSnapshot } from "./bridge";
const { invoke, listen } = vi.hoisted(() => ({invoke: vi.fn(), listen: vi.fn()}));
vi.mock("@tauri-apps/api/core", () => ({invoke}));
vi.mock("@tauri-apps/api/event", () => ({listen}));
const project = {root:"C:/Fixture",project_id:"fixture",workspace_format:1,name:"Fixture",description:"Description"};
function providerSnapshot(): ProviderSettingsSnapshot {
  const checked = Date.now()/1000;
  return {preferred_provider:"codex",selected_provider:"codex",generation:"connection-one",providers:["claude","codex","gemini","grok"].map(provider=>({provider,installed:provider==="codex",entrypoint:provider==="codex"?"C:/Tools/codex.exe":null,error:null})),account:{project_access:true,state:"paid",reason:"Paid subscription verified.",provider:"codex",generation:"connection-one",checked_at:checked,expires_at:checked+300,plan:"pro"},project_access:true,execution_allowed:true,models:[{id:"account-model",label:"Account model",reasoning_efforts:[],default_effort:null,is_default:true}],tiers:{High:{model:"account-model",reasoning_effort:null,recommended_model:"account-model"},Medium:{model:"account-model",reasoning_effort:null,recommended_model:"account-model"},Low:{model:"account-model",reasoning_effort:null,recommended_model:"account-model"}},usage:[]};
}
let settings: ReturnType<typeof providerSnapshot>;
let host: HTMLDivElement, root: Root;
const environment = globalThis as typeof globalThis & {IS_REACT_ACT_ENVIRONMENT:boolean};
beforeEach(() => {
  environment.IS_REACT_ACT_ENVIRONMENT=true;
  localStorage.clear();
  settings=providerSnapshot();
  vi.resetAllMocks();listen.mockResolvedValue(()=>undefined);
  invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
    if(command==="backend_snapshot")return{connection:"ready",desktop:{version:"0.1.0",identifier:"fixture"},handshake:{protocol_version:2,version:"0.1.0",methods:["gui.atlas","update.status"]},providers:{providers:[{provider:"local",command:[],available:true}]}};
    if(command==="select_project_directory")return"C:/Fixture/repo";
    const value=args?.method==="gui.providers.get"?settings
      :args?.method==="gui.atlas"?{base:"C:/Projects",capacity:48,projects:Array.from({length:12},(_,index)=>({...project,root:"C:/Project"+index,project_id:"id"+index,name:"Project"+index,available:true,atlas_slot:index}))}
      :args?.method==="gui.open"?project
      :args?.method==="gui.conversation.open"?{conversation_id:args.params.project?"project-conversation":"main-conversation",kind:args.params.project?"project":"main",project:args.params.project,messages:[],omitted:0}
      :args?.method==="gui.runs"?{runs:[]}
      :args?.method==="gui.trash"?{projects:[],total:0,next_cursor:null,revision:"empty"}
      :args?.method==="gui.summary"?{kind:args.params.kind,empty:true,items:[]}
      :args?.method==="gui.execute"?{empty:true,message:"No Tasks Yet"}
      :args?.method==="update.status"?{phase:"UNSUPPORTED",installed_version:"0.1.0",candidate_version:null,message:"Source preview",progress:0,error:null,can_start:false,can_finish:false}:{};
    return args?.method.startsWith("gui.")?{ok:true,value}:value;
  });
  host=document.createElement("div");document.body.append(host);root=createRoot(host);
});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();environment.IS_REACT_ACT_ENVIRONMENT=false;});
async function render(){await act(async()=>{root.render(<App/>);await new Promise(resolve=>setTimeout(resolve,0));});}
function button(text:string){const found=Array.from(host.querySelectorAll("button")).find(node=>node.textContent?.trim()===text || node.getAttribute("aria-label")===text);if(!found)throw new Error("Missing "+text);return found;}
async function click(text:string){await act(async()=>{button(text).click();await new Promise(resolve=>setTimeout(resolve,0));});}
async function startProject(action: "Create Project" | "Import Project", slot = 13) {
  await click(`Open slot ${slot}`);
  expect(host.querySelector("[role=dialog]")?.textContent).toContain("Add a project");
  await click(action);
}
describe("project GUI and Settings",()=>{
  it("keeps new Create and Import forms usable while another import runs",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let imports=0;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.import")return{ok:true,value:{operation:{operation_id:`parallel-import-${++imports}`,kind:"import",status:"RUNNING",phase:"Analyzing project",project:null,run:null}}};
      if(args?.method==="gui.operation.get")return{ok:true,value:{operation_id:args.params.operation_id,kind:"import",status:"RUNNING",phase:"Analyzing project",project:null,run:null}};
      return normalInvoke(command,args);
    });
    await render();await startProject("Import Project",13);
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    await click("Continue in background");await startProject("Create Project",14);
    expect(host.querySelector<HTMLInputElement>("#project-name")?.disabled).toBe(false);
    expect(button("Create Project").disabled).toBe(false);
    await click("Close dialog");await startProject("Import Project",15);
    expect(host.querySelector<HTMLTextAreaElement>("#import-description")?.disabled).toBe(false);
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    await click("Continue in background");
    expect(invoke.mock.calls.filter(call=>call[1]?.method==="gui.import")).toHaveLength(2);
    expect(host.querySelectorAll("[aria-label='Background import']")).toHaveLength(2);
  });
  it("retains two hidden rejected import starts and retries only the selected draft",async()=>{
    const rejectors:((failure:Error)=>void)[]=[];
    const picker=vi.spyOn(bridge,"selectProjectDirectory").mockResolvedValueOnce("C:/Source/Alpha").mockResolvedValueOnce("C:/Source/Beta");
    const start=vi.spyOn(bridge,"importProject").mockImplementation(()=>new Promise((_,reject)=>rejectors.push(reject)));
    try {
      await render();await startProject("Import Project",13);
      await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await Promise.resolve();});
      await click("Continue in background");await startProject("Import Project",14);
      await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await Promise.resolve();});
      await click("Continue in background");await click("Update");
      await act(async()=>{rejectors[1](new Error("Beta denied"));rejectors[0](new Error("Alpha denied"));await Promise.resolve();});
      expect(host.querySelector("[role=dialog]")?.textContent).toContain("Update Corinthos");
      const failures=Array.from(host.querySelectorAll<HTMLElement>("[aria-label='Failed import start']"));
      expect(failures).toHaveLength(2);
      expect(failures.map(node=>node.textContent).join(" ")).toContain("Alpha denied");
      expect(failures.map(node=>node.textContent).join(" ")).toContain("Beta denied");
      await click("Close dialog");
      await act(async()=>{failures.find(node=>node.textContent?.includes("Alpha"))!.querySelector<HTMLButtonElement>("button")!.click();});
      expect(host.querySelector("[role=dialog]")?.textContent).toContain("C:/Source/Alpha");
      start.mockResolvedValueOnce({operation:{operation_id:"alpha-retry",kind:"import",status:"RUNNING",phase:"Starting Alpha",project:null,run:null}});
      await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await Promise.resolve();});
      expect(start).toHaveBeenLastCalledWith("C:/Source/Alpha","","codex",12,undefined);
      expect(host.querySelector("[role=dialog]")?.textContent).toContain("Starting Alpha");
      expect(host.querySelector("[aria-label='Failed import start']")?.textContent).toContain("Beta denied");
    } finally {picker.mockRestore();start.mockRestore();}
  });
  it("retains a restore start failure after dismissal and retries its original project",async()=>{
    const retained={...project,project_id:"restore-owned",name:"Restore owned",lifecycle:"trashed"};
    const trash=vi.spyOn(bridge,"trash").mockResolvedValue({projects:[retained],total:1,next_cursor:null,revision:"trash"});
    let rejectRestore!:(error:Error)=>void;
    const lifecycle=vi.spyOn(bridge,"lifecycle").mockImplementation(async(_project,action)=>{
      if(action==="inspect")return{operation_id:"restore-inspect",kind:"lifecycle",status:"SUCCEEDED",phase:"Inspected",project:null,run:null,result:{inspection:{project:retained,identified:true,status:"identified",needs_path:false,repository:"C:/Source/Owned",source_kind:"external",mode:"repo_owner",local_head:"old",remote_head:"old",update_available:false,error:null}}};
      return new Promise((_,reject)=>{rejectRestore=reject;});
    });
    try {
      await render();await click("Open slot 13");await click("Restore Project");
      await act(async()=>{host.querySelector<HTMLButtonElement>(".restore-list button")!.click();await Promise.resolve();});
      await click("Maintain Local Version");await click("Close dialog");await click("Update");
      await act(async()=>{rejectRestore(new Error("Restore transport unavailable"));await Promise.resolve();});
      expect(host.querySelector("[role=dialog]")?.textContent).not.toContain("Restore transport unavailable");
      await click("Close dialog");await click("View project operation");
      expect(host.querySelector("[role=dialog]")?.textContent).toContain("Restore transport unavailable");
      lifecycle.mockResolvedValueOnce({operation_id:"restore-retry",kind:"lifecycle",status:"RUNNING",phase:"Restoring owned source",project:retained,run:null});
      await click("Retry project operation");
      expect(lifecycle).toHaveBeenLastCalledWith(retained,"restore",{strategy:"maintain",repository:undefined,atlas_slot:12});
      expect(host.querySelector("[role=dialog]")?.textContent).toContain("Restoring owned source");
    } finally {trash.mockRestore();lifecycle.mockRestore();}
  });
  it.each(["Close dialog","Cancel"])("closes an accepted restore with %s without cancelling it and leaves other project forms usable",async(closeControl)=>{
    const retained={...project,project_id:"running-restore",name:"Running restore",lifecycle:"trashed"};
    const trash=vi.spyOn(bridge,"trash").mockResolvedValue({projects:[retained],total:1,next_cursor:null,revision:"trash"});
    const operation={operation_id:"running-restoration",kind:"lifecycle" as const,status:"RUNNING" as const,phase:"Restoring source",project:retained,run:null};
    const lifecycle=vi.spyOn(bridge,"lifecycle").mockImplementation(async(_project,action)=>action==="inspect"?{operation_id:"running-inspection",kind:"lifecycle",status:"SUCCEEDED",phase:"Identified",project:null,run:null,result:{inspection:{project:retained,identified:true,status:"identified",needs_path:false,repository:"C:/Source/Running",source_kind:"external",mode:"repo_owner",local_head:"old",remote_head:"old",update_available:false,error:null}}}:operation);
    const read=vi.spyOn(bridge,"operation").mockResolvedValue(operation);
    const cancel=vi.spyOn(bridge,"cancelOperation").mockResolvedValue({...operation,status:"CANCELLED",phase:"Cancelled"});
    try {
      await render();await click("Open slot 13");await click("Restore Project");
      await act(async()=>{host.querySelector<HTMLButtonElement>(".restore-list button")!.click();await Promise.resolve();});
      await click("Maintain Local Version");await click(closeControl);
      expect(cancel).not.toHaveBeenCalled();
      expect(host.querySelector("[role=dialog]")).toBeNull();
      expect(host.querySelector("[aria-label='Retained restore operation']")?.textContent).toContain("Restoring source");
      await startProject("Create Project",14);
      expect(host.querySelector<HTMLInputElement>("#project-name")?.disabled).toBe(false);
      expect(lifecycle).toHaveBeenCalledTimes(2);
    } finally {trash.mockRestore();lifecycle.mockRestore();read.mockRestore();cancel.mockRestore();}
  });
  it.each(["Close dialog","Cancel"])("retains a pending restore after %s while another project form is open",async(closeControl)=>{
    const retained={...project,project_id:"pending-restore",name:"Pending restore",lifecycle:"trashed"};
    const trash=vi.spyOn(bridge,"trash").mockResolvedValue({projects:[retained],total:1,next_cursor:null,revision:"trash"});
    const operation={operation_id:"pending-restoration",kind:"lifecycle" as const,status:"RUNNING" as const,phase:"Restoring pending source",project:retained,run:null};
    let accept!:(value:typeof operation)=>void;
    const lifecycle=vi.spyOn(bridge,"lifecycle").mockImplementation(async(_project,action)=>action==="inspect"?{operation_id:"pending-inspection",kind:"lifecycle",status:"SUCCEEDED",phase:"Identified",project:null,run:null,result:{inspection:{project:retained,identified:true,status:"identified",needs_path:false,repository:"C:/Source/Pending",source_kind:"external",mode:"repo_owner",local_head:"old",remote_head:"old",update_available:false,error:null}}}:new Promise(resolve=>{accept=resolve;}));
    const read=vi.spyOn(bridge,"operation").mockResolvedValue(operation);
    const cancel=vi.spyOn(bridge,"cancelOperation").mockResolvedValue({...operation,status:"CANCELLED",phase:"Cancelled"});
    try {
      await render();await click("Open slot 13");await click("Restore Project");
      await act(async()=>{host.querySelector<HTMLButtonElement>(".restore-list button")!.click();await Promise.resolve();});
      await click("Maintain Local Version");await click(closeControl);
      expect(host.querySelector("[role=dialog]")).toBeNull();
      expect(host.querySelector("[aria-label='Retained restore operation']")).not.toBeNull();
      await startProject("Create Project",14);
      await act(async()=>{accept(operation);await Promise.resolve();});
      expect(cancel).not.toHaveBeenCalled();
      expect(host.querySelector("[role=dialog]")?.textContent).toContain("Create Project");
      expect(host.querySelector("[aria-label='Retained restore operation']")?.textContent).toContain("Restoring pending source");
      expect(lifecycle).toHaveBeenCalledTimes(2);
    } finally {trash.mockRestore();lifecycle.mockRestore();read.mockRestore();cancel.mockRestore();}
  });
  it("shortens only the selected panel title while retaining the full name and chat scope",async()=>{
    const full="👩‍💻".repeat(35);
    const open=vi.spyOn(bridge,"openProject").mockResolvedValue({...project,name:full});
    try {
      await render();expect(host.querySelector(".atlas-chat-dock h1")?.textContent).toBe("Main Chat");
      await click("Open project Project11");
      const heading=host.querySelector<HTMLElement>(".atlas-project-panel h2")!;
      expect(heading.textContent).toBe("👩‍💻".repeat(31)+"…");
      expect(heading.title).toBe(full);expect(heading.getAttribute("aria-label")).toBe(full);
      expect(host.querySelector(".atlas-chat-dock h1")?.textContent).toBe(full);
      expect(host.querySelector(".brand")?.classList.contains("atlas-surface")).toBe(true);
    } finally {open.mockRestore();}
  });
  it("keeps the viewed import bound while another finishes and cancels only that job",async()=>{
    const first={operation_id:"independent-first",kind:"import" as const,status:"RUNNING" as const,phase:"Analyzing first",project:null,run:null};
    const second={operation_id:"independent-second",kind:"import" as const,status:"RUNNING" as "RUNNING"|"SUCCEEDED",phase:"Analyzing second",project:null as typeof project|null,run:null};
    const completedProject={...project,project_id:"completed-second",name:"Completed second",available:true,atlas_slot:13};
    let secondSnapshot=second;
    const start=vi.spyOn(bridge,"importProject").mockResolvedValueOnce({operation:first}).mockResolvedValueOnce({operation:second});
    const read=vi.spyOn(bridge,"operation").mockImplementation(async id=>id===first.operation_id?first:secondSnapshot);
    const originalAtlas=bridge.atlas;
    const atlas=vi.spyOn(bridge,"atlas").mockImplementation(async()=>{
      const snapshot=await originalAtlas();
      return secondSnapshot.status==="SUCCEEDED"?{...snapshot,projects:[...snapshot.projects,completedProject]}:snapshot;
    });
    const cancel=vi.spyOn(bridge,"cancelOperation").mockResolvedValue({...first,status:"CANCELLED",phase:"Cancelled first"});
    try {
      await render();await startProject("Import Project",13);
      await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await Promise.resolve();});
      await click("Continue in background");await startProject("Import Project",14);
      await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await Promise.resolve();});
      await click("Continue in background");
      await act(async()=>{host.querySelector<HTMLElement>("[aria-label='Background import']")!.querySelector<HTMLButtonElement>("button")!.click();});
      secondSnapshot={...second,status:"SUCCEEDED",phase:"Second complete",project:completedProject};
      await act(async()=>{await new Promise(resolve=>setTimeout(resolve,600));});
      expect(host.querySelector("[aria-label='Open project Completed second']")).not.toBeNull();
      expect(host.querySelector("[role=dialog]")?.textContent).toContain("Analyzing first");
      expect(host.querySelector("[data-page=main]")).not.toBeNull();
      await click("Cancel import");
      expect(cancel).toHaveBeenCalledExactlyOnceWith(first.operation_id);
      expect(start).toHaveBeenCalledTimes(2);
    } finally {start.mockRestore();read.mockRestore();atlas.mockRestore();cancel.mockRestore();}
  });
  it("reopens a completed background restore as status without changing chat or redispatching",async()=>{
    const retained={...project,project_id:"background-restore",name:"Restored project",lifecycle:"trashed"};
    const trash=vi.spyOn(bridge,"trash").mockResolvedValue({projects:[retained],total:1,next_cursor:null,revision:"trash"});
    const operation={operation_id:"background-restoration",kind:"lifecycle" as const,status:"RUNNING" as "RUNNING"|"SUCCEEDED",phase:"Restoring source",project:retained,run:null};
    const lifecycle=vi.spyOn(bridge,"lifecycle").mockImplementation(async(_project,action)=>action==="inspect"?{operation_id:"background-inspection",kind:"lifecycle",status:"SUCCEEDED",phase:"Identified",project:null,run:null,result:{inspection:{project:retained,identified:true,status:"identified",needs_path:false,repository:"C:/Source/Owned",source_kind:"external",mode:"repo_owner",local_head:"old",remote_head:"old",update_available:false,error:null}}}:operation);
    const read=vi.spyOn(bridge,"operation").mockImplementation(async()=>operation);
    try {
      await render();await click("Open slot 13");await click("Restore Project");
      await act(async()=>{host.querySelector<HTMLButtonElement>(".restore-list button")!.click();await Promise.resolve();});
      await click("Maintain Local Version");await click("Close dialog");await click("Update");
      operation.status="SUCCEEDED";operation.phase="Project restored";
      await act(async()=>{await new Promise(resolve=>setTimeout(resolve,600));});
      expect(host.querySelector("[role=dialog]")?.textContent).toContain("Update Corinthos");
      await click("Close dialog");await click("View project operation");
      expect(host.querySelector("[role=dialog]")?.textContent).toContain("Project restored");
      expect(host.querySelector("[data-page=main]")).not.toBeNull();
      expect(lifecycle).toHaveBeenCalledTimes(2);
    } finally {trash.mockRestore();lifecycle.mockRestore();read.mockRestore();}
  });
  it("keeps Your Workspace to its slot numbers and opens projects from tiles",async()=>{
    await render();
    const workspace=host.querySelector("[aria-label='Atlas navigation']")!;
    expect(workspace.textContent).toContain("YOUR WORKSPACE");
    expect(workspace.querySelector(".atlas-project-count")?.textContent).toBe("12 / 48");
    expect(workspace.querySelector("button")).toBeNull();
    await click("Open project Project11");
    expect(host.querySelector(".atlas-project-panel h2")?.textContent).toBe("Fixture");
  });
  it("keeps the explicit dark-mode choice across pages and application remounts",async()=>{
    await render();await click("Settings");
    const toggle=()=>host.querySelector<HTMLInputElement>("[role='switch'][aria-label='Dark Mode']")!;
    expect(toggle().checked).toBe(false);
    expect(document.documentElement.dataset.corinthosTheme).toBe("light");
    await act(async()=>toggle().click());
    expect(document.documentElement.dataset.corinthosTheme).toBe("dark");
    await click("Back");await click("Open project Project11");await click("Settings");
    expect(toggle().checked).toBe(true);
    expect(document.documentElement.dataset.corinthosTheme).toBe("dark");
    await act(async()=>root.unmount());root=createRoot(host);await render();await click("Settings");
    expect(toggle().checked).toBe(true);
    expect(document.documentElement.dataset.corinthosTheme).toBe("dark");
    await act(async()=>toggle().click());
    expect(document.documentElement.dataset.corinthosTheme).toBe("light");
    await act(async()=>root.unmount());root=createRoot(host);await render();await click("Settings");
    expect(toggle().checked).toBe(false);
    expect(document.documentElement.dataset.corinthosTheme).toBe("light");
  });
  it("still switches theme when local preference storage is unavailable",async()=>{
    const read=vi.spyOn(Storage.prototype,"getItem").mockImplementation(()=>{throw new Error("Unavailable");});
    const write=vi.spyOn(Storage.prototype,"setItem").mockImplementation(()=>{throw new Error("Unavailable");});
    try {
      await render();await click("Settings");
      const toggle=host.querySelector<HTMLInputElement>("[role='switch'][aria-label='Dark Mode']")!;
      expect(toggle.checked).toBe(false);
      await act(async()=>toggle.click());
      expect(toggle.checked).toBe(true);
      expect(document.documentElement.dataset.corinthosTheme).toBe("dark");
      expect(host.querySelector("[role='alert']")).toBeNull();
    } finally { read.mockRestore();write.mockRestore(); }
  });
  it("keeps Restore Project visible and disabled when Trash is empty",async()=>{
    await render();await click("Open slot 13");
    expect(button("Restore Project").disabled).toBe(true);
    expect(button("Create Project").disabled).toBe(false);
    expect(button("Import Project").disabled).toBe(false);
  });
  it("shows a Trash loading failure instead of treating it as empty",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>args?.method==="gui.trash"?{ok:false,error:"Trash database unavailable"}:normalInvoke(command,args));
    await render();await click("Open slot 13");
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Trash database unavailable");
    expect(button("Restore Project").disabled).toBe(true);
    expect(button("Retry Trash status").disabled).toBe(false);
  });
  it("restores the original trashed identity into the clicked Atlas cell",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    const retained={...project,project_id:"retained-project",name:"Retained",managed:true,repository_mode:"repo_collaborator",lifecycle:"trashed"};
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.trash")return{ok:true,value:{projects:[retained],total:1,next_cursor:null,revision:"trash"}};
      if(args?.method==="gui.lifecycle")return{ok:true,value:{operation_id:args.params.action,kind:"lifecycle",status:"SUCCEEDED",phase:"Complete",project:args.params.action==="restore"?{...retained,lifecycle:"active"}:null,run:null,result:args.params.action==="inspect"?{action:"inspect",inspection:{identified:true,mode:"repo_collaborator",repository:"C:/Source",local_head:"same",remote_head:"same",update_available:false}}:{action:"restore",project_id:retained.project_id}}};
      return normalInvoke(command,args);
    });
    await render();await click("Open slot 20");await click("Restore Project");
    await act(async()=>{host.querySelector<HTMLButtonElement>(".restore-list button")!.click();await Promise.resolve();});
    await click("Maintain Local Version");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.lifecycle",params:{project:retained,action:"restore",strategy:"maintain",repository:undefined,atlas_slot:19}});
    expect(host.querySelector("[role=dialog]")).toBeNull();
    expect(host.querySelector(".atlas-project-panel h2")?.textContent).toBe("Retained");
    expect(invoke.mock.calls.some(([,args])=>args?.method==="gui.execute")).toBe(false);
  });
  it("keeps original-project lifecycle work cancellable after its dialog closes",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    const owned={...project,managed:true};
    const operation={operation_id:"trash-original",kind:"lifecycle",status:"RUNNING",phase:"Stopping owned work",project:owned,run:null};
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.open")return{ok:true,value:owned};
      if(args?.method==="gui.lifecycle" || args?.method==="gui.operation.get")return{ok:true,value:operation};
      if(args?.method==="gui.operation.cancel")return{ok:true,value:{...operation,status:"CANCELLED",phase:"Cancelled"}};
      return normalInvoke(command,args);
    });
    await render();await click("Open project Project11");await click("Delete Project");await click("Move to Trash");await click("Close dialog");
    expect(host.querySelector("[role=dialog]")).toBeNull();
    expect(host.querySelector("[aria-label='Project operation']")?.textContent).toContain("Stopping owned work");
    await click("Cancel operation");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.operation.cancel",params:{operation_id:"trash-original"}});
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.lifecycle",params:{project:owned,action:"trash"}});
  });
  it("adds a new idea to the original project and refreshes its Idea List",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let saved=false;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.idea.add"){saved=true;return{ok:true,value:{id:"new-idea",title:args.params.title,description:args.params.description}};}
      if(args?.method==="gui.summary" && args.params.kind==="ideas")return{ok:true,value:{kind:"ideas",empty:!saved,items:saved?["Ship capability: Owner description"]:[]}};
      return normalInvoke(command,args);
    });
    await render();await click("Open project Project11");await click("Idea List");await click("Add New Idea");
    const title=host.querySelector<HTMLInputElement>("#idea-title")!;
    const description=host.querySelector<HTMLTextAreaElement>("#idea-description")!;
    await act(async()=>{
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value")!.set!.call(title,"Ship capability");title.dispatchEvent(new Event("input",{bubbles:true}));
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,"value")!.set!.call(description,"Owner description");description.dispatchEvent(new Event("input",{bubbles:true}));
    });
    await click("Save Idea");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.idea.add",params:{project,title:"Ship capability",description:"Owner description"}});
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Ship capability: Owner description");
    expect(host.querySelector("#idea-title")).toBeNull();
    expect(invoke.mock.calls.some(([,args])=>args?.method==="gui.execute" || args?.method==="gui.conversation.send")).toBe(false);
  });
  it("keeps a delayed idea save on its original project and prevents duplicate submission",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    const other={...project,root:"C:/Other",project_id:"other",name:"Other"};
    let finish!:(value:unknown)=>void;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.idea.add")return new Promise(resolve=>{finish=resolve;});
      if(args?.method==="gui.open" && args.params.path==="C:/Project10")return{ok:true,value:other};
      if(args?.method==="gui.summary" && (args.params.project as typeof project)?.project_id==="other")return{ok:true,value:{kind:"ideas",empty:false,items:["Other project's idea"]}};
      return normalInvoke(command,args);
    });
    await render();await click("Open project Project11");await click("Idea List");await click("Add New Idea");
    const title=host.querySelector<HTMLInputElement>("#idea-title")!;
    await act(async()=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value")!.set!.call(title,"Original idea");title.dispatchEvent(new Event("input",{bubbles:true}));});
    await act(async()=>{
      const form=host.querySelector<HTMLFormElement>("form[aria-label='Add a new idea']")!;
      form.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));
      form.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));
    });
    expect(invoke.mock.calls.filter(([,args])=>args?.method==="gui.idea.add")).toHaveLength(1);
    await click("Close dialog");await click("Main");
    await act(async()=>{finish({ok:true,value:{id:"saved-original",title:"Original idea",description:""}});await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.querySelector("[role=dialog]")).toBeNull();
    expect(host.querySelector("[data-page=main]")).not.toBeNull();
    await click("Open project Project10");await click("Idea List");
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Other project's idea");
    expect(host.querySelector("[role=dialog]")?.textContent).not.toContain("Original idea");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.idea.add",params:{project,title:"Original idea",description:""}});
    expect((button("Add New Idea") as HTMLButtonElement).disabled).toBe(false);
  });
  it("retains an idea draft when saving fails",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>args?.method==="gui.idea.add"?{ok:false,error:"Project is busy"}:normalInvoke(command,args));
    await render();await click("Open project Project11");await click("Idea List");await click("Add New Idea");
    const title=host.querySelector<HTMLInputElement>("#idea-title")!;
    await act(async()=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value")!.set!.call(title,"Retain this idea");title.dispatchEvent(new Event("input",{bubbles:true}));});
    await click("Save Idea");
    expect(host.querySelector<HTMLInputElement>("#idea-title")?.value).toBe("Retain this idea");
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Project is busy");
    expect((button("Save Idea") as HTMLButtonElement).disabled).toBe(false);
  });
  it("keeps an execution dialog on its project when an earlier tile selection finishes",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let finish!:(value:unknown)=>void;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>args?.method==="gui.open" && args.params.path==="C:/Project10"?new Promise(resolve=>{finish=resolve;}):normalInvoke(command,args));
    await render();await click("Open project Project11");await click("Open project Project10");await click("Execute Task");
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Fixture");
    await act(async()=>{finish({ok:true,value:{...project,project_id:"another-project",root:"C:/Other",name:"Other"}});await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.querySelector(".atlas-project-panel h2")?.textContent).toBe("Fixture");
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Fixture");
  });
  it("reports a conversation failure owned by the selected project tile",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.conversation.open" && args.params.project)throw new Error("Project context unreadable");
      return normalInvoke(command,args);
    });
    await render();await click("Open project Project11");
    expect(host.querySelector(".error-banner")?.textContent).toContain("Project context unreadable");
  });
  it("keeps Main selected when an earlier project tile open finishes late",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let finish!:(value:unknown)=>void;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>args?.method==="gui.open"?new Promise(resolve=>{finish=resolve;}):normalInvoke(command,args));
    await render();await click("Open project Project11");await click("Main");
    expect(host.querySelector("[data-page=main]")).not.toBeNull();
    await act(async()=>{finish({ok:true,value:project});await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.querySelector("[data-page=main]")).not.toBeNull();
    expect(invoke.mock.calls.filter(call=>call[1]?.method==="gui.conversation.open").every(call=>call[1]?.params.project===null)).toBe(true);
  });
  it("hides project transcript after access is lost while keeping owned cancellation",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.conversation.open" && args.params.project)return{ok:true,value:{conversation_id:"private-project",kind:"project",project,messages:[{role:"assistant",text:"Private project context"}],omitted:0}};
      if(args?.method==="gui.runs")return{ok:true,value:{runs:[{run_id:"owned-run",skill:"codemaster",status:"RUNNING",integrated:false,error:null,engine:true}]}};
      if(args?.method==="gui.provider.disconnect")return{ok:true,value:{...settings,project_access:false,execution_allowed:false,account:{...settings.account,project_access:false,state:"signed_out",expires_at:null,reason:"Reconnect provider"}}};
      return normalInvoke(command,args);
    });
    await render();await click("Open project Project11");await click("Show conversation");
    expect(host.querySelector("[role=log]")?.textContent).toContain("Private project context");
    await click("Settings");await click("Disconnect");await click("Back");
    expect(host.textContent).not.toContain("Private project context");
    expect(host.querySelector("[role=log]")).toBeNull();
    expect(button("Cancel run").disabled).toBe(false);
  });
  it("selects a project tile in place and switches its conversation scope",async()=>{
    await render();
    await click("Show conversation");
    await act(async()=>{const textarea=host.querySelector<HTMLTextAreaElement>("textarea")!;Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,"value")!.set!.call(textarea,"Main draft");textarea.dispatchEvent(new Event("input",{bubbles:true}));});
    await click("Open project Project11");
    expect(host.querySelector("[data-page=project]")).not.toBeNull();
    expect(host.querySelector("h1")?.textContent).toBe('Fixture');
    expect(button("Show conversation").getAttribute("aria-expanded")).toBe("false");
    expect(host.querySelector<HTMLTextAreaElement>("textarea")?.value).toBe("");
    expect(host.querySelector("[aria-label='Atlas project world']")).not.toBeNull();
    expect(host.querySelector(".project-actions")?.textContent).toContain("Idea List");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.open",params:{path:"C:/Project11"}});
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.conversation.open",params:{project}});
    await click("Show conversation");
    await click("Main");
    expect(host.querySelector("[data-page=main]")).not.toBeNull();
    expect(host.querySelector("h1")?.textContent).toBe("Main Chat");
    expect(button("Show conversation").getAttribute("aria-expanded")).toBe("false");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.conversation.open",params:{project:null}});
  });
  it("retains the clicked cell through the creation chooser and form",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>args?.method==="gui.create"?{ok:true,value:{operation_id:"created",kind:"create",status:"SUCCEEDED",phase:"Done",project,run:null}}:normalInvoke(command,args));
    await render();await startProject("Create Project",20);
    await act(async()=>{const input=host.querySelector<HTMLInputElement>("#project-name")!;Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value")!.set!.call(input,"My new project");input.dispatchEvent(new Event("input",{bubbles:true}));});
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.create",params:{name:"My new project",description:"",atlas_slot:19}});
  });
  it("retains the clicked cell through folder selection and import",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>args?.method==="gui.import"?{ok:true,value:{project}}:normalInvoke(command,args));
    await render();await startProject("Import Project",20);
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.import",params:{path:"C:/Fixture/repo",description:"",provider:"codex",atlas_slot:19}});
  });
  it("retains unavailable and overflow project entries in the Atlas list",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>args?.method==="gui.atlas"?{ok:true,value:{base:"C:/Projects",capacity:48,projects:[{...project,name:"Unavailable source",available:false,atlas_slot:0},{...project,root:"C:/Overflow",project_id:"overflow",name:"Retained overflow",available:true,atlas_slot:null}]}}:normalInvoke(command,args));
    await render();await click("Existing projects");
    const entries=host.querySelectorAll<HTMLButtonElement>(".recents button");
    expect(entries).toHaveLength(3);
    expect(entries[0].disabled).toBe(true);
    expect(entries[1].textContent).toContain("Retained overflow");
    expect(entries[1].disabled).toBe(false);
    expect(host.textContent).toContain("Outside Atlas capacity");
    expect(host.querySelector(".atlas-project-panel .recents")).toBeNull();
    await click("... Choose Other");
    expect(invoke).toHaveBeenCalledWith("select_project_directory");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.open",params:{path:"C:/Fixture/repo"}});
  });
  it("does not replace a later dialog when an import folder selection returns",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let finish!:(value:unknown)=>void;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>command==="select_project_directory"?new Promise(resolve=>{finish=resolve;}):normalInvoke(command,args));
    await render();await click("Open slot 13");await click("Import Project");
    await act(async()=>host.querySelector<HTMLButtonElement>("[aria-label='Close dialog']")!.click());
    await click("Update");
    await act(async()=>{finish("C:/Chosen later");await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Update Corinthos");
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.import")).toBe(false);
  });
  it("opens Main without project work and anchors Update",async()=>{
    await render();
    expect(host.querySelectorAll("h1")).toHaveLength(1);
    expect(host.querySelector("h1")?.textContent).toBe("Main Chat");
    expect(host.querySelector(".atlas-header")?.textContent).toBe("");
    expect(Array.from(host.querySelectorAll(".atlas-footer button")).map(node=>node.textContent?.trim())).toEqual(["Update","Settings"]);
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.conversation.open",params:{project:null}});
    expect(invoke.mock.calls.some(call=>["skill.run","gui.execute","gui.create"].includes(call[1]?.method))).toBe(false);
  });
  it("hides footer controls and version only on Settings and restores them on Back",async()=>{
    await render();
    expect(host.querySelector(".atlas-footer")).not.toBeNull();
    await click("Settings");
    expect(host.querySelector(".definitions h1")?.textContent).toBe("Settings");
    expect(host.querySelector(".atlas-footer")).toBeNull();
    await click("Back");
    expect(host.querySelector(".atlas-footer")).not.toBeNull();
    await click("Update");
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Update Corinthos");
  });
  it("keeps zoom above the composer row and aligns the footer after input height changes",async()=>{
    let toolbarTop=420, notify=()=>{};
    class ObservedResize implements ResizeObserver {
      constructor(callback:ResizeObserverCallback){notify=()=>callback([],this);}
      observe(){} unobserve(){} disconnect(){}
    }
    vi.stubGlobal("ResizeObserver",ObservedResize);
    const bounds=vi.spyOn(Element.prototype,"getBoundingClientRect").mockImplementation(function(this:Element){
      const bottom=this.classList.contains("app-shell")?600:this.classList.contains("atlas-scene")?392:this.matches("form[aria-label='Send a message']")?564:0;
      const top=this.hasAttribute("data-composer-toolbar")?toolbarTop:0;
      return {x:0,y:top,top,bottom,left:0,right:0,width:0,height:bottom-top,toJSON:()=>({})} as DOMRect;
    });
    try{
      await render();
      const shell=host.querySelector<HTMLElement>(".app-shell")!;
      expect(shell.style.getPropertyValue("--atlas-tools-clearance")).toBe("-16px");
      expect(shell.style.getPropertyValue("--atlas-footer-bottom")).toBe("36px");
      toolbarTop=320;
      await act(async()=>notify());
      const clearance=parseFloat(shell.style.getPropertyValue("--atlas-tools-clearance"));
      expect(392-clearance).toBeLessThanOrEqual(toolbarTop-12);
      expect(shell.style.getPropertyValue("--atlas-footer-bottom")).toBe("36px");
    }finally{bounds.mockRestore();vi.unstubAllGlobals();}
  });
  it("keeps Settings open when initial provider settings arrive and initializes Main on Back",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let finish!:(value:unknown)=>void;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>args?.method==="gui.providers.get"?new Promise(resolve=>{finish=resolve;}):normalInvoke(command,args));
    await render();expect(button("Settings").disabled).toBe(false);await click("Settings");
    await act(async()=>{finish({ok:true,value:settings});await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.querySelector("[data-page=definitions]")).not.toBeNull();
    expect(host.querySelector<HTMLSelectElement>("#definition-provider")?.value).toBe("codex");
    expect(button("Disconnect").disabled).toBe(false);
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.conversation.open")).toBe(false);
    await click("Back");
    expect(host.textContent).toContain("Main Chat");
    expect(host.querySelector<HTMLTextAreaElement>("textarea")?.disabled).toBe(false);
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.conversation.open",params:{project:null}});
  });
  it("keeps a provider choice and Settings when startup settings are superseded",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let finish!:(value:unknown)=>void;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>args?.method==="gui.providers.get"?new Promise(resolve=>{finish=resolve;}):normalInvoke(command,args));
    await render();await click("Settings");
    await act(async()=>{const select=host.querySelector<HTMLSelectElement>("#definition-provider")!;select.value="gemini";select.dispatchEvent(new Event("change",{bubbles:true}));});
    await act(async()=>{finish({ok:true,value:settings});await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.querySelector("[data-page=definitions]")).not.toBeNull();
    expect(host.querySelector<HTMLSelectElement>("#definition-provider")?.value).toBe("gemini");
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.conversation.open")).toBe(false);
    await click("Back");
    expect(host.textContent).toContain("Main Chat");
    expect(host.querySelector<HTMLTextAreaElement>("textarea")?.disabled).toBe(true);
  });
  it("keeps Settings open when startup project discovery finishes",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let finish!:(value:unknown)=>void;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>args?.method==="gui.atlas"?new Promise(resolve=>{finish=resolve;}):normalInvoke(command,args));
    await render();await click("Settings");
    await act(async()=>{finish({ok:true,value:{base:"C:/Projects",projects:[]}});await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.querySelector("[data-page=definitions]")).not.toBeNull();
    await click("Back");
    expect(host.querySelector<HTMLTextAreaElement>("textarea")?.disabled).toBe(false);
  });
  it("has exactly two creation fields and a passive cancel",async()=>{
    await render();await startProject("Create Project");expect(host.querySelector("[role=dialog]")?.querySelectorAll("input,textarea")).toHaveLength(2);await click("Cancel");
    expect(host.querySelector("[role=dialog]")).toBeNull();expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.create")).toBe(false);
  });
  it("retains every Atlas project beyond ten and opens the selected project tile",async()=>{
    await render();expect(host.querySelectorAll("button[aria-label^='Open project ']")).toHaveLength(12);await click("Open project Project11");
    expect(invoke).not.toHaveBeenCalledWith("select_project_directory");expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.open",params:{path:"C:/Project11"}});
    expect(host.querySelector(".atlas-chat-dock h1")?.textContent).toBe("Fixture");
  });
  it("reads summaries without dispatch and uses exact empty/task states",async()=>{
    await render();await click("Open project Project11");await click("Idea List");expect(host.querySelector("[role=dialog]")?.textContent).toContain("Nothing Yet");
    await act(async()=>host.querySelector<HTMLButtonElement>("[aria-label='Close dialog']")!.click());await click("Task List");expect(host.querySelector("[role=dialog]")?.textContent).toContain("Nothing Yet");
    await act(async()=>host.querySelector<HTMLButtonElement>("[aria-label='Close dialog']")!.click());
    expect(invoke.mock.calls.filter(call=>call[1]?.method==="gui.summary")).toHaveLength(2);expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.execute")).toBe(false);
    await click("Execute Task");expect(host.querySelector("[role=dialog]")?.textContent).toContain("Nothing Yet");
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.execute")).toBe(false);
  });
  it("locks project actions without verified paid access and keeps Settings and Update available",async()=>{
    settings={...settings,preferred_provider:null,selected_provider:null,project_access:false,execution_allowed:false,account:{...settings.account,project_access:false,state:"unknown",reason:"Verify your subscription."}};
    await render();
    expect(host.querySelector<HTMLButtonElement>("[aria-label^=\"Open slot \"]")?.disabled).toBe(true);
    expect(Array.from(host.querySelectorAll("button")).some(node=>node.textContent?.trim()==="Resume Project")).toBe(false);
    expect(host.querySelector(".slot-options")).toBeNull();
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.atlas")).toBe(false);
    await click("Settings");
    expect(host.querySelector(".sidebar")).toBeNull();
    expect(host.querySelector(".definitions-header h1")?.textContent).toBe("Settings");
    expect(Array.from(host.querySelectorAll("button")).filter(node=>node.textContent==="Update")).toHaveLength(0);
    expect(host.textContent).toContain("Language");
    expect(host.textContent).toContain("Dark Mode");
    expect(host.querySelector<HTMLSelectElement>("#definition-provider")?.value).toBe("");
    expect(invoke.mock.calls.some(call=>["gui.provider.connect","gui.provider.refresh"].includes(call[1]?.method))).toBe(false);
    await click("Back");
    await click("Update");
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Update Corinthos");
  });
  it("restores the preferred provider and refreshes stale proof without starting login",async()=>{
    settings={...settings,project_access:false,execution_allowed:false,account:{...settings.account,project_access:false,state:"stale",expires_at:Date.now()/1000-1,reason:"Verification expired"}};
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(command==="backend_snapshot")return{connection:"ready",desktop:{version:"0.1.0",identifier:"fixture"},handshake:{protocol_version:2,version:"0.1.0",methods:[]},providers:{providers:[{provider:"claude",command:[],available:true},{provider:"codex",command:[],available:true}]}};
      if(args?.method==="gui.provider.refresh")return{ok:true,value:{operation_id:"refresh-op",kind:"provider",status:"RUNNING",phase:"Verifying provider",project:null,run:null}};
      return normalInvoke(command,args);
    });
    await render();await click("Settings");
    expect(host.querySelector<HTMLSelectElement>("#definition-provider")?.value).toBe("codex");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.provider.refresh",params:{provider:"codex"}});
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.provider.connect")).toBe(false);
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.atlas")).toBe(false);
  });
  it("ignores a delayed connection after selecting another provider",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let finish!:(value:unknown)=>void;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.provider.connect")return new Promise(resolve=>{finish=resolve;});
      if(args?.method==="gui.operation.cancel")return{ok:true,value:{operation_id:"old-provider",kind:"provider",status:"CANCELLED",phase:"Cancelled",project:null,run:null}};
      return normalInvoke(command,args);
    });
    await render();await click("Settings");await click("Connect");
    await act(async()=>{const select=host.querySelector<HTMLSelectElement>("#definition-provider")!;select.value="gemini";select.dispatchEvent(new Event("change",{bubbles:true}));});
    await act(async()=>{finish({ok:true,value:{operation_id:"old-provider",kind:"provider",status:"RUNNING",phase:"Connecting Codex",project:null,run:null}});await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.querySelector<HTMLSelectElement>("#definition-provider")?.value).toBe("gemini");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.operation.cancel",params:{operation_id:"old-provider"}});
    await click("Back");expect(host.querySelector<HTMLButtonElement>("[aria-label^=\"Open slot \"]")?.disabled).toBe(true);
  });
  it("restores a first-ever pending login after restart without starting another connection",async()=>{
    settings={...settings,operation_id:"restored-provider",preferred_provider:null,selected_provider:"codex",project_access:false,execution_allowed:false,account:{...settings.account,project_access:false,state:"unknown",expires_at:null,reason:"Complete provider sign-in"}};
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.operation.get")return{ok:true,value:{operation_id:"restored-provider",kind:"provider",status:"RUNNING",phase:"Complete native sign-in",project:null,run:null}};
      if(args?.method==="gui.operation.cancel")return{ok:true,value:{operation_id:"restored-provider",kind:"provider",status:"CANCELLED",phase:"Cancelled",project:null,run:null}};
      return normalInvoke(command,args);
    });
    await render();await click("Settings");
    expect(host.querySelector<HTMLSelectElement>("#definition-provider")?.value).toBe("codex");
    expect(host.textContent).toContain("Complete native sign-in");
    expect(invoke.mock.calls.some(call=>["gui.provider.connect","gui.provider.refresh"].includes(call[1]?.method))).toBe(false);
    await click("Cancel connection");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.operation.cancel",params:{operation_id:"restored-provider"}});
  });
  it("keeps owned run cancellation available after disconnecting and returning to Main",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.runs")return{ok:true,value:{runs:[{run_id:"owned-run",skill:"codemaster",status:"RUNNING",integrated:false,error:null,engine:true}]}};
      if(args?.method==="gui.provider.disconnect")return{ok:true,value:{...settings,project_access:false,execution_allowed:false,account:{...settings.account,project_access:false,state:"signed_out",expires_at:null,reason:"Reconnect provider"}}};
      if(args?.method==="gui.run.action")return{ok:true,value:{operation_id:"cancel-op",kind:"action",status:"RUNNING",phase:"Cancelling",project,run:{run_id:"owned-run",project_id:project.project_id,engine:true}}};
      return normalInvoke(command,args);
    });
    await render();await click("Open project Project11");await click("Settings");await click("Disconnect");await click("Back");
    expect(host.textContent).toContain("Project access is locked");expect(button("Cancel run").disabled).toBe(false);
    await act(async()=>{host.querySelector<HTMLButtonElement>("[aria-label='Main page']")!.click();await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.textContent).toContain("Main Chat");expect(button("Cancel run").disabled).toBe(false);
    await click("Cancel run");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.run.action",params:{project,run_id:"owned-run",action:"cancel",summary:""}});
    expect(Array.from(host.querySelectorAll("button")).some(node=>node.textContent?.trim()==="Resume Project")).toBe(false);
  });
  it.each([false,true])("keeps queued project conversation cancellation after disconnect (Main: %s)",async(onMain)=>{
    const normalInvoke=invoke.getMockImplementation()!;
    const operation={operation_id:"queued-conversation",kind:"conversation",status:onMain?"RUNNING":"STARTING",phase:"Waiting for account verification",project,run:null};
    const conversation={conversation_id:"project-conversation",kind:"project",project,messages:[{role:"assistant",text:"",operation_id:operation.operation_id,status:operation.status}],omitted:0};
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.conversation.open"&&args.params.project || args?.method==="gui.conversation.get")return{ok:true,value:conversation};
      if(args?.method==="gui.operation.get")return{ok:true,value:operation};
      if(args?.method==="gui.provider.disconnect")return{ok:true,value:{...settings,project_access:false,execution_allowed:false,account:{...settings.account,project_access:false,state:"signed_out",expires_at:null,reason:"Reconnect provider"}}};
      if(args?.method==="gui.operation.cancel")return{ok:true,value:{...operation,status:"CANCELLED",phase:"Cancelled"}};
      return normalInvoke(command,args);
    });
    await render();await click("Open project Project11");await click("Settings");await click("Disconnect");await click("Back");
    expect(host.textContent).toContain("Project access is locked");
    if(onMain)await act(async()=>{host.querySelector<HTMLButtonElement>("[aria-label='Main page']")!.click();await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.querySelectorAll(".run-card")).toHaveLength(1);
    expect(host.querySelector(".run-card [role=status]")?.textContent).toContain(operation.status);
    expect(host.querySelector(".run-card")?.textContent).toContain(operation.phase);
    expect(button("Cancel operation").disabled).toBe(false);await click("Cancel operation");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.operation.cancel",params:{operation_id:operation.operation_id}});
  });
  it("retains a queued conversation failure in the locked project",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let failed=false;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      const status=failed?"FAILED":"STARTING";
      const conversation={conversation_id:"project-conversation",kind:"project",project,messages:[{role:"assistant",text:"",operation_id:"queued-conversation",status}],omitted:0};
      if(args?.method==="gui.conversation.open"&&args.params.project || args?.method==="gui.conversation.get")return{ok:true,value:conversation};
      if(args?.method==="gui.operation.get")return{ok:true,value:{operation_id:"queued-conversation",kind:"conversation",status,phase:"Account verification",project,run:null,...(failed?{error:"Verification failed before dispatch"}:{})}};
      if(args?.method==="gui.provider.disconnect")return{ok:true,value:{...settings,project_access:false,execution_allowed:false,account:{...settings.account,project_access:false,state:"signed_out",expires_at:null,reason:"Reconnect provider"}}};
      return normalInvoke(command,args);
    });
    await render();await click("Open project Project11");await click("Settings");await click("Disconnect");await click("Back");
    await act(async()=>{failed=true;await new Promise(resolve=>setTimeout(resolve,500));});
    expect(host.querySelector(".run-card [role=status]")?.textContent).toContain("FAILED");
    expect(host.querySelector(".run-card [role=alert]")?.textContent).toContain("Verification failed before dispatch");
    expect(Array.from(host.querySelectorAll("button")).some(node=>node.textContent==="Cancel operation")).toBe(false);
  });
  it("replaces a queued conversation card with its assigned run",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let assigned=false;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      const conversation={conversation_id:"project-conversation",kind:"project",project,messages:[{role:"assistant",text:"",operation_id:"queued-conversation",status:"RUNNING",...(assigned?{run_id:"assigned-run"}:{})}],omitted:0};
      if(args?.method==="gui.conversation.open"&&args.params.project || args?.method==="gui.conversation.get")return{ok:true,value:conversation};
      if(args?.method==="gui.operation.get")return{ok:true,value:{operation_id:"queued-conversation",kind:"conversation",status:"RUNNING",phase:"Starting reply",project,run:assigned?{run_id:"assigned-run",project_id:project.project_id}:null}};
      if(args?.method==="gui.run.get")return{ok:true,value:{run_id:"assigned-run",status:"RUNNING",integrated:false,error:null}};
      if(args?.method==="gui.conversation.output")return{ok:true,value:{text:"",cursor:0,complete:false}};
      return normalInvoke(command,args);
    });
    await render();await click("Open project Project11");
    expect(host.querySelectorAll(".run-card")).toHaveLength(1);expect(button("Cancel operation").disabled).toBe(false);
    await act(async()=>{assigned=true;await new Promise(resolve=>setTimeout(resolve,500));});
    expect(host.querySelectorAll(".run-card")).toHaveLength(1);expect(button("Cancel run").disabled).toBe(false);
    expect(Array.from(host.querySelectorAll(".run-card button")).some(node=>node.textContent==="Cancel operation")).toBe(false);
  });
  it("keeps queued execution cancellation available after disconnect",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    const operation={operation_id:"queued-execution",kind:"execute",status:"STARTING",phase:"Waiting for account verification",project,run:null};
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.summary")return{ok:true,value:{kind:"tasks",empty:false,items:["First group"],groups:[{id:"first",title:"First group",status:"pending"}]}};
      if(args?.method==="gui.execute")return{ok:true,value:{empty:false,operation}};
      if(args?.method==="gui.operation.get")return{ok:true,value:operation};
      if(args?.method==="gui.provider.disconnect")return{ok:true,value:{...settings,project_access:false,execution_allowed:false,account:{...settings.account,project_access:false,state:"signed_out",expires_at:null,reason:"Reconnect provider"}}};
      if(args?.method==="gui.operation.cancel")return{ok:true,value:{...operation,status:"CANCELLED",phase:"Cancelled"}};
      return normalInvoke(command,args);
    });
    await render();await click("Open project Project11");await click("Execute Task");
    await act(async()=>host.querySelector<HTMLInputElement>("[role=dialog] input[type=checkbox]")!.click());await click("Execute selected groups");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.execute",params:{project,provider:"codex",group_ids:["first"]}});
    await click("Settings");await click("Disconnect");await click("Back");
    expect(host.textContent).toContain("Project access is locked");expect(host.querySelector(".run-card")?.textContent).toContain("Task operation");
    await click("Cancel operation");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.operation.cancel",params:{operation_id:operation.operation_id}});
  });
  it("selects explicit groups before dispatching codemaster",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.summary"&&args.params.kind==="tasks")return{ok:true,value:{kind:"tasks",empty:false,items:["First group","Second group"],groups:[{id:"group-one",title:"First group",status:"pending"},{id:"group-two",title:"Second group",status:"pending"}]}};
      if(args?.method==="gui.execute")return{ok:true,value:{empty:false,operation:{operation_id:"execute-op",kind:"execute",status:"RUNNING",phase:"Executing",project,run:null}}};
      return normalInvoke(command,args);
    });
    await render();await click("Open project Project11");await click("Execute Task");
    expect(host.querySelectorAll("[role=dialog] input[type=checkbox]")).toHaveLength(2);
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.execute")).toBe(false);
    await act(async()=>host.querySelectorAll<HTMLInputElement>("[role=dialog] input[type=checkbox]")[1].click());
    await click("Execute selected groups");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.execute",params:{project,provider:"codex",group_ids:["group-two"]}});
  });
  it("loads further groups without losing earlier selections or project identity",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.summary")return{ok:true,value:args.params.cursor===100?{kind:"tasks",empty:false,items:["Later group"],groups:[{id:"later",title:"Later group",status:"pending"}],next_cursor:null}:{kind:"tasks",empty:false,items:["First group"],groups:[{id:"first",title:"First group",status:"pending"}],next_cursor:100}};
      if(args?.method==="gui.execute")return{ok:true,value:{empty:false,operation:{operation_id:"execute-op",kind:"execute",status:"RUNNING",phase:"Executing",project,run:null}}};
      return normalInvoke(command,args);
    });
    await render();await click("Open project Project11");await click("Execute Task");
    await act(async()=>host.querySelector<HTMLInputElement>("[role=dialog] input[type=checkbox]")!.click());
    await click("Load more");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.summary",params:{project,kind:"tasks",cursor:100}});
    const boxes=host.querySelectorAll<HTMLInputElement>("[role=dialog] input[type=checkbox]");
    expect(boxes).toHaveLength(2);expect(boxes[0].checked).toBe(true);
    await act(async()=>boxes[1].click());await click("Execute selected groups");
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.execute",params:{project,provider:"codex",group_ids:["first","later"]}});
  });
  it("retains paid project access but disables execution when allowance is unavailable",async()=>{
    settings={...settings,execution_allowed:false};
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.summary")return{ok:true,value:{kind:"tasks",empty:false,items:["First group"],groups:[{id:"first",title:"First group",status:"pending"}],next_cursor:null}};
      return normalInvoke(command,args);
    });
    await render();await click("Open project Project11");await click("Execute Task");
    expect(host.querySelector("[role=dialog] input[type=checkbox]")).not.toBeNull();
    expect(button("Execute selected groups").disabled).toBe(true);
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("allowance");
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.execute")).toBe(false);
  });
  it("keeps selected groups from dispatching when paid access has no execution allowance",async()=>{
    settings={...settings,execution_allowed:false};
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.summary")return{ok:true,value:{kind:"tasks",empty:false,items:["First group"],groups:[{id:"first",title:"First group",status:"pending"}],next_cursor:null}};
      return normalInvoke(command,args);
    });
    await render();expect(button("Open project Project11").disabled).toBe(false);
    await click("Open project Project11");await click("Execute Task");
    const group=host.querySelector<HTMLInputElement>("[role=dialog] input[type=checkbox]")!;
    expect(group.disabled).toBe(false);
    await act(async()=>group.click());
    expect(group.checked).toBe(true);
    expect(button("Execute selected groups").disabled).toBe(true);
    await click("Execute selected groups");
    expect(group.checked).toBe(true);
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.execute")).toBe(false);
  });
  it("collects an import description and retains recoverable failures",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    const failed={...project,status:"failed",import_error:"Analysis unavailable"};
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.import")return{ok:true,value:{operation:{operation_id:"import-op",kind:"import",status:"FAILED",phase:"Analysis",project:failed,run:null,error:"Analysis unavailable"}}};
      return normalInvoke(command,args);
    });
    await render();await startProject("Import Project");
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.import")).toBe(false);
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Project description");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.textContent).toContain("Import incomplete");
    await click("Retry import");
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.atlas",params:{}});
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.import"&&call[1].params.action==="retry"&&call[1].params.project.project_id===failed.project_id)).toBe(true);
  });
  it("keeps Update open when an earlier import retry finishes",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.import")return{ok:true,value:{operation:{operation_id:"retry-op",kind:"import",status:args.params.action==="retry"?"RUNNING":"FAILED",phase:"Analysis",project:{...project,status:"failed"},run:null,error:"Retry analysis"}}};
      if(args?.method==="gui.operation.get")return{ok:true,value:{operation_id:"retry-op",kind:"import",status:"SUCCEEDED",phase:"Done",project,run:null}};
      return normalInvoke(command,args);
    });
    await render();await startProject("Import Project");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    await click("Retry import");await click("Update");
    await act(async()=>{await new Promise(resolve=>setTimeout(resolve,600));});
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Update Corinthos");
    expect(host.textContent).toContain("Main Chat");
  });
  it.each(["create"])("cancels a delayed %s start from its closed dialog",async(kind)=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let finishStart:(value:unknown)=>void=()=>undefined;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method===`gui.${kind}`)return new Promise(resolve=>{finishStart=resolve;});
      if(args?.method==="gui.operation.cancel")return{ok:true,value:{operation_id:"late-op",kind,status:"CANCELLED",phase:"Stopped",project:null,run:null}};
      return normalInvoke(command,args);
    });
    await render();await startProject(kind==="create"?"Create Project":"Import Project");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    await act(async()=>host.querySelector<HTMLButtonElement>("[aria-label='Close dialog']")!.click());await click("Update");
    await act(async()=>{const operation={operation_id:"late-op",kind,status:"RUNNING",phase:"Starting",project:null,run:null};finishStart({ok:true,value:kind==="create"?operation:{operation}});await new Promise(resolve=>setTimeout(resolve,0));});
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.operation.cancel"&&call[1].params.operation_id==="late-op")).toBe(true);
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Update Corinthos");
  });
  it("keeps an active import running in the background with its percentage and reopens it without redispatch",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let operation={operation_id:"background-import",kind:"import",status:"RUNNING",phase:"Analyzing project",progress_percent:60,project:null as typeof project|null,run:null};
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.import")return{ok:true,value:{operation}};
      if(args?.method==="gui.operation.get")return{ok:true,value:operation};
      return normalInvoke(command,args);
    });
    await render();await startProject("Import Project");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.querySelector("[role=dialog] [role=progressbar]")?.getAttribute("aria-valuenow")).toBe("60");
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Analyzing project");
    await click("Continue in background");
    expect(host.querySelector("[role=dialog]")).toBeNull();
    expect(host.querySelector("[aria-label='Background import']")?.textContent).toContain("60%");
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.operation.cancel")).toBe(false);
    await click("View import");
    expect(host.querySelector("[role=dialog] [role=progressbar]")?.getAttribute("aria-valuenow")).toBe("60");
    expect(invoke.mock.calls.filter(call=>call[1]?.method==="gui.import")).toHaveLength(1);
    await click("Close dialog");await click("Update");
    operation={...operation,status:"SUCCEEDED",phase:"Import complete",progress_percent:100,project};
    await act(async()=>{await new Promise(resolve=>setTimeout(resolve,600));});
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Update Corinthos");
    expect(host.querySelector("[data-page=main]")).not.toBeNull();
    await click("Close dialog");await click("View import");
    expect(host.querySelector("[role=dialog] [role=progressbar]")?.getAttribute("aria-valuenow")).toBe("100");
    expect(host.querySelector("[role=dialog] [role=progressbar]")?.getAttribute("aria-busy")).toBe("false");
  });
  it("retains an import whose start response arrives after its dialog closed",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let finishStart:(value:unknown)=>void=()=>undefined;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.import")return new Promise(resolve=>{finishStart=resolve;});
      return normalInvoke(command,args);
    });
    await render();await startProject("Import Project");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    await click("Close dialog");await click("Update");
    await act(async()=>{finishStart({ok:true,value:{operation:{operation_id:"late-import",kind:"import",status:"RUNNING",phase:"Preparing graph",progress_percent:30,project:null,run:null}}});await new Promise(resolve=>setTimeout(resolve,0));});
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.operation.cancel")).toBe(false);
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Update Corinthos");
    await click("Close dialog");await click("View import");
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("30%");
    expect(invoke.mock.calls.filter(call=>call[1]?.method==="gui.import")).toHaveLength(1);
  });
  it("keeps explicit import cancellation separate, including while its start is pending",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let finishStart:(value:unknown)=>void=()=>undefined;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.import")return new Promise(resolve=>{finishStart=resolve;});
      if(args?.method==="gui.operation.cancel")return{ok:true,value:{operation_id:"cancel-import",kind:"import",status:"CANCELLED",phase:"Cancelled",progress_percent:0,project:null,run:null}};
      return normalInvoke(command,args);
    });
    await render();await startProject("Import Project");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    await click("Cancel import");await click("Close dialog");await click("Update");
    await act(async()=>{finishStart({ok:true,value:{operation:{operation_id:"cancel-import",kind:"import",status:"RUNNING",phase:"Starting",progress_percent:0,project:null,run:null}}});await new Promise(resolve=>setTimeout(resolve,0));});
    expect(invoke.mock.calls.filter(call=>call[1]?.method==="gui.operation.cancel"&&call[1].params.operation_id==="cancel-import")).toHaveLength(1);
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Update Corinthos");
  });
  it("retains a hidden import failure and its retry on the original project",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let failed=false;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.import")return{ok:true,value:{operation:{operation_id:args.params.action==="retry"?"retried-background":"failed-background",kind:"import",status:"RUNNING",phase:"Analyzing project",progress_percent:60,project,run:null}}};
      if(args?.method==="gui.operation.get")return{ok:true,value:{operation_id:"failed-background",kind:"import",status:failed?"FAILED":"RUNNING",phase:"Analyzing project",progress_percent:60,project,run:null,error:failed?"Analysis unavailable":undefined}};
      return normalInvoke(command,args);
    });
    await render();await startProject("Import Project");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    await act(async()=>document.dispatchEvent(new KeyboardEvent("keydown",{key:"Escape",bubbles:true})));
    expect(host.querySelector("[role=dialog]")).toBeNull();
    await click("Update");failed=true;
    await act(async()=>{await new Promise(resolve=>setTimeout(resolve,600));});
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Update Corinthos");
    await click("Close dialog");
    expect(host.querySelector("[aria-label='Incomplete project import']")?.textContent).toContain("Analysis unavailable");
    await click("Retry import");
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.import"&&call[1].params.action==="retry"&&call[1].params.project.project_id===project.project_id)).toBe(true);
  });
  it("queues cancellation for a retry started from a reopened terminal import",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let finishStart:(value:unknown)=>void=()=>undefined;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.import")return new Promise(resolve=>{finishStart=resolve;});
      if(args?.method==="gui.operation.cancel")return{ok:true,value:{operation_id:args.params.operation_id,kind:"import",status:"CANCELLED",phase:"Cancelled",project,run:null}};
      return normalInvoke(command,args);
    });
    await render();await startProject("Import Project");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await Promise.resolve();});
    await click("Close dialog");
    await act(async()=>{finishStart({ok:true,value:{operation:{operation_id:"old-import",kind:"import",status:"FAILED",phase:"Analysis failed",progress_percent:60,project,run:null,error:"Analysis unavailable"}}});await new Promise(resolve=>setTimeout(resolve,0));});
    await click("View import");
    await act(async()=>{Array.from(host.querySelectorAll<HTMLButtonElement>("[role=dialog] button")).find(node=>node.textContent==="Retry import")!.click();await Promise.resolve();});
    expect(host.querySelector("[role=dialog] [role=progressbar]")?.getAttribute("aria-valuenow")).toBe("0");
    await click("Cancel import");await click("Close dialog");
    await act(async()=>{finishStart({ok:true,value:{operation:{operation_id:"new-import",kind:"import",status:"RUNNING",phase:"Starting",project,run:null}}});await new Promise(resolve=>setTimeout(resolve,0));});
    expect(invoke.mock.calls.filter(call=>call[1]?.method==="gui.operation.cancel").map(call=>call[1].params.operation_id)).toEqual(["new-import"]);
  });
  it("does not navigate on a hidden retry's direct project response",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let finishRetry:(value:unknown)=>void=()=>undefined;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.import")return args.params.action==="retry" ? new Promise(resolve=>{finishRetry=resolve;}) : {ok:true,value:{operation:{operation_id:"failed-import",kind:"import",status:"FAILED",phase:"Analysis",project,run:null,error:"Analysis unavailable"}}};
      return normalInvoke(command,args);
    });
    await render();await startProject("Import Project");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await Promise.resolve();});
    await click("Retry import");await click("Update");
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.import" && call[1].params.action==="retry")).toBe(true);
    const refreshes=invoke.mock.calls.filter(call=>call[1]?.method==="gui.atlas").length;
    await act(async()=>{finishRetry({ok:true,value:{project}});await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.textContent).toContain("Project ready.");
    expect(host.querySelector("[aria-label='Incomplete project import']")).toBeNull();
    expect(invoke.mock.calls.filter(call=>call[1]?.method==="gui.atlas").length).toBeGreaterThan(refreshes);
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Update Corinthos");
    expect(host.querySelector("[data-page=main]")).not.toBeNull();
  });
  it("keeps a newer modal and Main when direct import waits for Atlas refresh",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let finishRefresh:(value:unknown)=>void=()=>undefined;
    let completing=false;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.import"){completing=true;return{ok:true,value:{project}};}
      if(args?.method==="gui.atlas" && completing){completing=false;return new Promise(resolve=>{finishRefresh=resolve;});}
      return normalInvoke(command,args);
    });
    await render();await startProject("Import Project");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.textContent).toContain("Project ready.");
    expect(host.querySelector("[role=dialog]")).toBeNull();
    await click("Update");
    await act(async()=>{finishRefresh(await normalInvoke("workspace_request",{method:"gui.atlas",params:{}}));await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Update Corinthos");
    expect(host.querySelector("[data-page=main]")).not.toBeNull();
    expect(host.textContent).toContain("Main Chat");
  });
  it("retains a hidden rejected start as its original import draft without contaminating Update",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let rejectStart:(error:Error)=>void=()=>undefined;
    let first=true;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.import" && first){first=false;return new Promise((_,reject)=>{rejectStart=reject;});}
      if(args?.method==="gui.import")return{ok:true,value:{operation:{operation_id:"draft-retry",kind:"import",status:"RUNNING",phase:"Starting",project:null,run:null}}};
      return normalInvoke(command,args);
    });
    await render();await startProject("Import Project");
    await act(async()=>{const text=host.querySelector<HTMLTextAreaElement>("#import-description")!;Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,"value")!.set!.call(text,"Original purpose");text.dispatchEvent(new Event("input",{bubbles:true}));const mode=host.querySelector<HTMLSelectElement>("#import-repository-mode")!;mode.value="no_repo";mode.dispatchEvent(new Event("change",{bubbles:true}));});
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await Promise.resolve();});
    await click("Continue in background");await click("Update");
    await act(async()=>{rejectStart(new Error("Start transport unavailable"));await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.querySelector("[role=dialog]")?.textContent).not.toContain("Start transport unavailable");
    await click("Close dialog");
    expect(host.querySelector("[aria-label='Failed import start']")?.textContent).toContain("Start transport unavailable");
    await click("View import");
    expect(host.querySelector<HTMLTextAreaElement>("#import-description")?.value).toBe("Original purpose");
    expect(host.querySelector<HTMLSelectElement>("#import-repository-mode")?.value).toBe("no_repo");
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("C:/Fixture/repo");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await Promise.resolve();});
    expect(invoke.mock.calls.filter(call=>call[1]?.method==="gui.import")).toHaveLength(2);
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.import",params:{path:"C:/Fixture/repo",description:"Original purpose",provider:"codex",atlas_slot:12,repository_mode:"no_repo"}});
    expect(host.querySelector("[aria-label='Failed import start']")).toBeNull();
  });
  it("retains hidden retry start rejection for its original project",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let rejectRetry:(error:Error)=>void=()=>undefined;
    let attempts=0;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.import")return args.params.action==="retry" && ++attempts===1 ? new Promise((_,reject)=>{rejectRetry=reject;}) : {ok:true,value:{operation:{operation_id:"failed-retry",kind:"import",status:"FAILED",phase:"Analysis",project,run:null,error:"Analysis unavailable"}}};
      return normalInvoke(command,args);
    });
    await render();await startProject("Import Project");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    await click("Retry import");await click("Update");
    expect(invoke.mock.calls.filter(call=>call[1]?.method==="gui.import"&&call[1].params.action==="retry")).toHaveLength(1);
    await act(async()=>{rejectRetry(new Error("Retry transport unavailable"));await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.querySelector("[role=dialog]")?.textContent).not.toContain("Retry transport unavailable");
    await click("Close dialog");
    expect(host.querySelector("[aria-label='Failed import start']")?.textContent).toContain("Retry transport unavailable");
    await click("View import");
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Fixture");
    await act(async()=>{Array.from(host.querySelectorAll<HTMLButtonElement>("[role=dialog] button")).find(node=>node.textContent==="Retry import")!.click();await new Promise(resolve=>setTimeout(resolve,0));});
    expect(invoke.mock.calls.filter(call=>call[1]?.method==="gui.import"&&call[1].params.action==="retry")).toHaveLength(2);
    expect(invoke).toHaveBeenCalledWith("workspace_request",{method:"gui.import",params:{path:project.root,action:"retry",project,provider:"codex"}});
  });
  it("keeps a newer create request busy when a hidden import retry finishes",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let rejectRetry:(error:Error)=>void=()=>undefined;
    let finishCreate:(value:unknown)=>void=()=>undefined;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.import")return args.params.action==="retry" ? new Promise((_,reject)=>{rejectRetry=reject;}) : {ok:true,value:{operation:{operation_id:"busy-retry",kind:"import",status:"FAILED",phase:"Analysis",project,run:null,error:"Analysis unavailable"}}};
      if(args?.method==="gui.create")return new Promise(resolve=>{finishCreate=resolve;});
      return normalInvoke(command,args);
    });
    await render();await startProject("Import Project");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    await click("Retry import");
    expect(invoke.mock.calls.filter(call=>call[1]?.method==="gui.import"&&call[1].params.action==="retry")).toHaveLength(1);
    await startProject("Create Project");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    expect(button("Create Project").disabled).toBe(true);
    await act(async()=>{rejectRetry(new Error("Retry request rejected"));await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.querySelector("[aria-label='Failed import start']")?.textContent).toContain("Retry request rejected");
    expect(button("Create Project").disabled).toBe(true);
    expect(invoke.mock.calls.filter(call=>call[1]?.method==="gui.create")).toHaveLength(1);
    await act(async()=>{finishCreate({ok:true,value:{operation_id:"create-after-retry",kind:"create",status:"CANCELLED",phase:"Cancelled",project:null,run:null}});await new Promise(resolve=>setTimeout(resolve,0));});
  });
  it("retains a delayed execution without closing the replacement dialog",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let finishStart:(value:unknown)=>void=()=>undefined;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.summary")return{ok:true,value:{kind:"tasks",empty:false,items:["First"],groups:[{id:"first",title:"First",status:"pending"}]}};
      if(args?.method==="gui.execute")return new Promise(resolve=>{finishStart=resolve;});
      return normalInvoke(command,args);
    });
    await render();await click("Open project Project11");await click("Execute Task");
    await act(async()=>host.querySelector<HTMLInputElement>("[role=dialog] input[type=checkbox]")!.click());await click("Execute selected groups");
    await act(async()=>host.querySelector<HTMLButtonElement>("[aria-label='Close dialog']")!.click());await click("Update");
    await act(async()=>{finishStart({ok:true,value:{empty:false,operation:{operation_id:"execute-op",kind:"execute",status:"RUNNING",phase:"Executing",project,run:null}}});await new Promise(resolve=>setTimeout(resolve,0));});
    expect(host.querySelector("[role=dialog]")?.textContent).toContain("Update Corinthos");
  });
  it("does not cancel a background import when closing Update",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.import")return{ok:true,value:{operation:{operation_id:"retry-op",kind:"import",status:args.params.action==="retry"?"RUNNING":"FAILED",phase:"Analysis",project:{...project,status:"failed"},run:null,error:"Retry analysis"}}};
      if(args?.method==="gui.operation.cancel")return{ok:true,value:{operation_id:"retry-op",kind:"import",status:"CANCELLED",phase:"Stopped",project:null,run:null}};
      return normalInvoke(command,args);
    });
    await render();await startProject("Import Project");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    await click("Retry import");await click("Update");
    await act(async()=>{host.querySelector<HTMLButtonElement>("[aria-label='Close dialog']")!.click();await new Promise(resolve=>setTimeout(resolve,0));});
    expect(invoke.mock.calls.some(call=>call[1]?.method==="gui.operation.cancel")).toBe(false);
    expect(host.querySelector("[role=dialog]")).toBeNull();
  });
  it("discards an incomplete import through its detached operation",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.import")return{ok:true,value:{operation:{operation_id:args.params.action==="discard"?"discard-import-op":"import-op",kind:"import",status:args.params.action==="discard"?"RUNNING":"FAILED",phase:"Import",project:args.params.action==="discard"?null:{...project,status:"failed"},run:null,error:"Retry analysis"}}};
      if(args?.method==="gui.operation.get")return{ok:true,value:{operation_id:"discard-import-op",kind:"import",status:"SUCCEEDED",phase:"Done",project:null,run:null,result:{discarded:project.project_id,message:"Owned import discarded"}}};
      return normalInvoke(command,args);
    });
    await render();await startProject("Import Project");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));await new Promise(resolve=>setTimeout(resolve,0));});
    await click("Discard incomplete import");
    await act(async()=>{await new Promise(resolve=>setTimeout(resolve,600));});
    expect(host.querySelector("[aria-label='Incomplete project import']")).toBeNull();
    expect(host.textContent).toContain("Owned import discarded");
    expect(host.textContent).not.toContain("operation failed");
  });
  it("keeps codemaster histories out of legacy Apply and Discard actions",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.runs")return{ok:true,value:{runs:[{run_id:"engine-run",skill:"codemaster",status:"FAILED",integrated:false,error:null,engine:true}]}};
      return normalInvoke(command,args);
    });
    await render();await click("Open project Project11");
    expect(host.querySelector(".run-card")?.textContent).toContain("Task history retained");
    expect(Array.from(host.querySelectorAll(".run-card button")).map(button=>button.textContent)).not.toContain("Apply Changes");
    expect(Array.from(host.querySelectorAll(".run-card button")).map(button=>button.textContent)).not.toContain("Discard");
  });
  it("keeps an archived successful runtime result visible without an Apply action",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(args?.method==="gui.runs")return{ok:true,value:{runs:[{run_id:"archived-run",skill:"conversation",status:"SUCCEEDED",integrated:false,error:null,archived:true}]}};
      return normalInvoke(command,args);
    });
    await render();await click("Open project Project11");
    const card=host.querySelector(".run-card");
    expect(card?.textContent).toContain("Archived");
    expect(card?.textContent).toContain("SUCCEEDED");
    expect(Array.from(card!.querySelectorAll("button")).map(button=>button.textContent)).not.toContain("Apply Changes");
  });
  it("retires discarded runs without polling removed artifacts",async()=>{
    const normalInvoke=invoke.getMockImplementation()!;
    let discarded=false;
    const message={role:"assistant",text:"Retained conversation reply",run_id:"run-one",status:"SUCCEEDED"};
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(command!=="workspace_request")return normalInvoke(command,args);
      let value;
      if(args?.method==="gui.conversation.open"&&args.params.project)value={conversation_id:"project-conversation",kind:"project",project,messages:[message],omitted:0};
      else if(args?.method==="gui.runs")value={runs:[{run_id:"run-one",skill:"conversation",status:"SUCCEEDED",integrated:false,error:null}]};
      else if(args?.method==="gui.conversation.output"){
        if(discarded)throw new Error("Stale output request after discard");
        value={text:message.text,cursor:message.text.length,complete:true};
      }else if(args?.method==="gui.run.action")value={operation_id:"discard-op",kind:"action",status:"RUNNING",phase:"Discarding",project,run:{run_id:"run-one",project_id:project.project_id}};
      else if(args?.method==="gui.operation.get"){
        discarded=true;
        value={operation_id:"discard-op",kind:"action",status:"SUCCEEDED",phase:"Done",project,run:{run_id:"run-one",project_id:project.project_id},result:{discarded:"run-one"}};
      }else if(args?.method==="gui.conversation.get")value={conversation_id:"project-conversation",kind:"project",project,messages:[{role:"assistant",text:message.text}],omitted:0};
      else if(args?.method==="gui.run.get"){
        if(discarded)throw new Error("Stale run request after discard");
        value={run_id:"run-one",status:"SUCCEEDED",integrated:false,error:null};
      }else return normalInvoke(command,args);
      return{ok:true,value};
    });
    await render();await click("Open project Project11");
    await click("Discard");
    await act(async()=>{host.querySelector<HTMLFormElement>("[role=dialog] form")!.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));});
    await act(async()=>{await new Promise(resolve=>setTimeout(resolve,500));});
    expect(discarded).toBe(true);expect(host.querySelector(".run-card")).toBeNull();
    const retiredRequests=invoke.mock.calls.filter(call=>["gui.conversation.output","gui.run.get"].includes(call[1]?.method)).length;
    await act(async()=>{await new Promise(resolve=>setTimeout(resolve,1000));});
    expect(invoke.mock.calls.filter(call=>["gui.conversation.output","gui.run.get"].includes(call[1]?.method))).toHaveLength(retiredRequests);
    expect(host.textContent).toContain(message.text);expect(host.textContent).not.toContain("Stale");
  });
  it.each([false,true])("merges a delayed final chunk into latest terminal state (switch page: %s)",async(switchPage)=>{
    const normalInvoke=invoke.getMockImplementation()!;
    const initialMessages=[{role:"user",text:"Original question"},{role:"assistant",text:"",operation_id:"conversation-op",run_id:"run-one",status:"RUNNING"}];
    const terminalMessages=[initialMessages[0],{...initialMessages[1],status:"SUCCEEDED",text:"finished reply"},{role:"user",text:"Retained newer message"}];
    let operationReads=0,outputRequested=false;
    let finishOutput!:(value:unknown)=>void;
    const output=new Promise(resolve=>{finishOutput=resolve;});
    invoke.mockImplementation(async(command:string,args?:{method:string;params:Record<string,unknown>})=>{
      if(command!=="workspace_request")return normalInvoke(command,args);
      let value;
      if(args?.method==="gui.conversation.open"&&args.params.project)value={conversation_id:"project-conversation",kind:"project",project,messages:operationReads>1?terminalMessages:initialMessages,omitted:0};
      else if(args?.method==="gui.operation.get")value={operation_id:"conversation-op",kind:"conversation",status:++operationReads===1?"RUNNING":"SUCCEEDED",phase:"Reply",project,run:{run_id:"run-one",project_id:project.project_id}};
      else if(args?.method==="gui.conversation.get")value={conversation_id:"project-conversation",kind:"project",project,messages:terminalMessages,omitted:0};
      else if(args?.method==="gui.conversation.output"){outputRequested=true;value=await output;}
      else if(args?.method==="gui.run.get")value={run_id:"run-one",status:"SUCCEEDED",integrated:false,error:null};
      else return normalInvoke(command,args);
      return{ok:true,value};
    });
    await render();await click("Open project Project11");
    expect(host.querySelector<HTMLTextAreaElement>("textarea")?.disabled).toBe(true);
    await act(async()=>{await new Promise(resolve=>setTimeout(resolve,500));});
    expect(outputRequested).toBe(true);
    if(switchPage)await act(async()=>{host.querySelector<HTMLButtonElement>("[aria-label='Main page']")!.click();});
    await act(async()=>{finishOutput({text:"finished reply",cursor:14,complete:true});await new Promise(resolve=>setTimeout(resolve,0));});
    if(switchPage){
      expect(host.textContent).toContain("Main Chat");expect(host.textContent).not.toContain("finished reply");
      await click("Open project Project11");
    }
    expect(host.querySelector<HTMLTextAreaElement>("textarea")?.disabled).toBe(false);
    expect(host.querySelector("[role=log]")?.textContent).toContain("SUCCEEDED");
    expect(host.querySelector("[role=log]")?.textContent).not.toContain("RUNNING");
    expect(host.querySelector("[role=log]")?.textContent).toContain("Retained newer message");
    expect(host.textContent?.match(/finished reply/g)).toHaveLength(1);
  });
});
