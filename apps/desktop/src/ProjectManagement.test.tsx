// SPDX-License-Identifier: MPL-2.0
import { act, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RepositoryProject, RestoreProject } from "./ProjectManagement";
import { bridge, type GuiOperation, type ProjectRef, type RepositorySnapshot, type RestoreInspection } from "./bridge";

const project: ProjectRef = {root:"C:/Managed/fixture",project_id:"fixture",workspace_format:1,name:"Retained project",description:"Owner purpose",managed:true,repository_mode:"repo_owner",lifecycle:"trashed"};
const inspection = (fields: Partial<RestoreInspection> = {}): RestoreInspection => ({project,identified:true,status:"update_available",needs_path:false,repository:"C:/Source/fixture",source_kind:"external",mode:"repo_owner",local_head:"old-main",remote_head:"new-main",update_available:true,error:null,...fields});
const repository: RepositorySnapshot = {project_id:project.project_id,mode:"repo_owner",source_kind:"external",repository:"C:/Source/fixture",base_branch:"main",generation:"policy-one",github:{connected:true,state:"connected",account_login:"fixture-user",full_name:"fixture-owner/repository",role:"admin",can_push:true,can_open_pr:true,can_merge:true,error:null}};
const environment = globalThis as typeof globalThis & {IS_REACT_ACT_ENVIRONMENT:boolean};
let host: HTMLDivElement, root: Root;
let updateOperation: (value: GuiOperation) => void;
let operationCount = 0;
const onRestored = vi.fn(async (_value: ProjectRef) => undefined);
const onClose = vi.fn();
function operation(kind: GuiOperation["kind"] = "lifecycle"): GuiOperation {
  return {operation_id:`operation-${++operationCount}`,kind,status:"RUNNING",phase:"Working",project,run:null};
}
function Harness({kind}: {kind:"restore"|"repository"}) {
  const [operations,setOperations] = useState<Record<string,GuiOperation>>({});
  const onOperation = (value: GuiOperation) => setOperations(previous => ({...previous,[value.operation_id]:value}));
  updateOperation = onOperation;
  return kind === "restore" ? <RestoreProject slot={7} operations={operations} onOperation={onOperation} onRestored={onRestored} onClose={onClose}/> : <RepositoryProject project={project} operations={operations} onOperation={onOperation}/>;
}
beforeEach(() => {
  environment.IS_REACT_ACT_ENVIRONMENT=true;
  vi.restoreAllMocks();onRestored.mockClear();onClose.mockClear();operationCount=0;
  vi.spyOn(bridge,"trash").mockResolvedValue({projects:[project],total:1,next_cursor:null,revision:"trash-one"});
  vi.spyOn(bridge,"lifecycle").mockImplementation(async()=>operation());
  vi.spyOn(bridge,"repository").mockResolvedValue(repository);
  vi.spyOn(bridge,"integrations").mockResolvedValue({project_id:project.project_id,mode:"repo_owner",generation:"policy-one",candidates:[]});
  host=document.createElement("div");document.body.append(host);root=createRoot(host);
});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();environment.IS_REACT_ACT_ENVIRONMENT=false;});
async function render(kind:"restore"|"repository"="restore") {await act(async()=>{root.render(<Harness kind={kind}/>);await Promise.resolve();});}
function button(name:string) {
  const result=Array.from(host.querySelectorAll<HTMLButtonElement>("button")).find(node=>node.textContent?.trim()===name || node.getAttribute("aria-label")===name);
  if(!result)throw new Error(`Missing button: ${name}`);
  return result;
}
async function click(name:string) {await act(async()=>{button(name).click();await Promise.resolve();});}
async function choose() {await act(async()=>{host.querySelector<HTMLButtonElement>(".restore-list button")!.click();await Promise.resolve();});}
async function complete(result: GuiOperation["result"], fields: Partial<GuiOperation> = {}) {
  await act(async()=>{updateOperation({operation_id:`operation-${operationCount}`,kind:"lifecycle",status:"SUCCEEDED",phase:"Complete",project:null,run:null,result,...fields});await Promise.resolve();});
}

describe("project lifecycle management",()=>{
  it("retries failed identity with a new path and restores the original project into the chosen slot",async()=>{
    vi.spyOn(bridge,"selectProjectDirectory").mockResolvedValue("C:/Moved/fixture");
    await render();await choose();
    expect(bridge.lifecycle).toHaveBeenLastCalledWith(project,"inspect");
    await complete({inspection:inspection({identified:false,needs_path:true,status:"needs_path",error:"Project identification failed."})});
    expect(host.textContent).toContain("Project identification failed.");
    expect(button("Permanently Delete").disabled).toBe(false);
    expect(button("Cancel").disabled).toBe(false);
    await click("Select New Path");
    expect(bridge.lifecycle).toHaveBeenLastCalledWith(project,"inspect",{repository:"C:/Moved/fixture"});
    await complete({inspection:inspection({repository:"C:/Moved/fixture",update_available:false})});
    await click("Maintain Local Version");
    expect(bridge.lifecycle).toHaveBeenLastCalledWith(project,"restore",{strategy:"maintain",repository:"C:/Moved/fixture",atlas_slot:7});
    await complete({source_updated:false,analysis_incomplete:false},{project:{...project,lifecycle:"active"}});
    expect(onRestored).toHaveBeenCalledWith({...project,lifecycle:"active"});
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("keeps updated code in Trash after failed analysis and permits only Retry Update",async()=>{
    await render();await choose();await complete({inspection:inspection()});
    await click("Update Local Version");
    expect(bridge.lifecycle).toHaveBeenLastCalledWith(project,"restore",{strategy:"update",repository:undefined,atlas_slot:7});
    await complete({source_updated:true,analysis_incomplete:true,retained_project:project});
    expect(host.textContent).toContain("The project remains in Trash");
    expect(button("Maintain Local Version").disabled).toBe(true);
    expect(button("Retry Update").disabled).toBe(false);
    expect(onRestored).not.toHaveBeenCalled();expect(onClose).not.toHaveBeenCalled();
    await click("Retry Update");
    expect(bridge.lifecycle).toHaveBeenLastCalledWith(project,"restore",{strategy:"update",repository:undefined,atlas_slot:7});
  });

  it("restores No Repo without exposing a GitHub version update",async()=>{
    await render();await choose();await complete({inspection:inspection({mode:"no_repo",source_kind:"managed-local",update_available:false,remote_head:null})});
    expect(host.textContent).not.toContain("Update Local Version");
    expect(button("Select New Path").disabled).toBe(true);
    await click("Restore Project");
    expect(bridge.lifecycle).toHaveBeenLastCalledWith(project,"restore",{strategy:"maintain",repository:undefined,atlas_slot:7});
  });

  it("offers Retry Update when reopening retained incomplete analysis at an already updated main",async()=>{
    await render();await choose();
    const retainedInspection={...inspection({update_available:false,local_head:"new-main"}),analysis_incomplete:true};
    await complete({inspection:retainedInspection});
    expect(button("Maintain Local Version").disabled).toBe(true);
    expect(button("Retry Update").disabled).toBe(false);
    await click("Retry Update");
    expect(bridge.lifecycle).toHaveBeenLastCalledWith(project,"restore",{strategy:"update",repository:undefined,atlas_slot:7});
  });
});

describe("repository candidate authorization",()=>{
  it("clears an older-page selection when refreshing replaces the loaded snapshot",async()=>{
    const authorize=vi.spyOn(bridge,"authorizeIntegrations").mockImplementation(async()=>operation("integration"));
    vi.mocked(bridge.integrations)
      .mockResolvedValueOnce({project_id:project.project_id,mode:"repo_owner",generation:"policy-one",candidates:[{id:"newer",title:"Newer",status:"awaiting_authorization"}],next_cursor:12})
      .mockResolvedValueOnce({project_id:project.project_id,mode:"repo_owner",generation:"policy-one",candidates:[{id:"older",title:"Older",status:"awaiting_authorization"}],next_cursor:null})
      .mockResolvedValueOnce({project_id:project.project_id,mode:"repo_owner",generation:"policy-one",candidates:[{id:"newer",title:"Newer",status:"awaiting_authorization"}],next_cursor:null});
    await render("repository");await click("Load more candidates");
    await act(async()=>{host.querySelectorAll<HTMLInputElement>("input[type=checkbox]")[1].click();});
    await click("Refresh repository status");
    expect(host.textContent).not.toContain("Authorize selected merges");
    expect(host.querySelector<HTMLInputElement>("input[type=checkbox]")?.checked).toBe(false);
    await act(async()=>{host.querySelector<HTMLInputElement>("input[type=checkbox]")!.click();});
    await click("Authorize selected merges");
    expect(authorize).toHaveBeenCalledExactlyOnceWith(project,["newer"]);
  });

  it("keeps archived candidate outcomes visible without offering their authorization",async()=>{
    vi.mocked(bridge.integrations).mockResolvedValue({project_id:project.project_id,mode:"repo_owner",generation:"policy-one",candidates:[{id:"archived",title:"Old tested change",status:"awaiting_authorization",archived:true},{id:"current",title:"Current change",status:"awaiting_authorization"}]});
    await render("repository");
    expect(host.textContent).toContain("Old tested change");
    expect(host.textContent).toContain("Archived");
    expect(host.querySelectorAll("input[type=checkbox]")).toHaveLength(1);
  });

  it("refreshes merge outcomes through an explicit operation without authorizing a merge",async()=>{
    const reconcile=vi.spyOn(bridge,"reconcileIntegrations").mockImplementation(async()=>operation("integration"));
    const authorize=vi.spyOn(bridge,"authorizeIntegrations");
    vi.mocked(bridge.integrations).mockResolvedValue({project_id:project.project_id,mode:"repo_owner",generation:"policy-one",candidates:[{id:"queued",title:"Queued change",status:"awaiting_github_merge"}]});
    await render("repository");await click("Refresh merge outcomes");
    expect(reconcile).toHaveBeenCalledExactlyOnceWith(project);
    expect(authorize).not.toHaveBeenCalled();
    await complete({integration:{status:"success",groups:[{id:"queued",title:"Queued change",status:"merged_remotely"}]}},{kind:"integration"});
    expect(bridge.integrations).toHaveBeenCalledTimes(2);
  });

  it("loads older bounded candidate pages before authorizing a selected older candidate",async()=>{
    const authorize=vi.spyOn(bridge,"authorizeIntegrations").mockImplementation(async()=>operation("integration"));
    vi.mocked(bridge.integrations)
      .mockResolvedValueOnce({project_id:project.project_id,mode:"repo_owner",generation:"policy-one",candidates:[{id:"newer",title:"Newer candidate",status:"awaiting_authorization"}],total:2,next_cursor:12})
      .mockResolvedValueOnce({project_id:project.project_id,mode:"repo_owner",generation:"policy-one",candidates:[{id:"older",title:"Older candidate",status:"awaiting_authorization"}],total:2,next_cursor:null});
    await render("repository");
    expect(host.textContent).not.toContain("Older candidate");
    await click("Load more candidates");
    expect(bridge.integrations).toHaveBeenLastCalledWith(project,12);
    expect(host.textContent).toContain("Newer candidate");expect(host.textContent).toContain("Older candidate");
    await act(async()=>{host.querySelectorAll<HTMLInputElement>("input[type=checkbox]")[1].click();});
    await click("Authorize selected merges");
    expect(authorize).toHaveBeenCalledExactlyOnceWith(project,["older"]);
  });
  it("authorizes only the selected tested candidate after an explicit user action",async()=>{
    const authorize = vi.spyOn(bridge,"authorizeIntegrations").mockImplementation(async()=>operation("integration"));
    vi.mocked(bridge.integrations).mockResolvedValue({project_id:project.project_id,mode:"repo_owner",generation:"policy-one",candidates:[{id:"candidate-one",title:"Tested change",status:"awaiting_authorization",candidate:"1234567890abcdef"},{id:"candidate-two",title:"Other change",status:"awaiting_authorization"}]});
    await render("repository");
    expect(authorize).not.toHaveBeenCalled();
    await act(async()=>{host.querySelector<HTMLInputElement>("input[type=checkbox]")!.click();});
    expect(authorize).not.toHaveBeenCalled();
    expect(host.textContent).toContain("fixture-owner/repository/main");
    await click("Authorize selected merges");
    expect(authorize).toHaveBeenCalledExactlyOnceWith(project,["candidate-one"]);
  });

  it("displays pending and uncertain remote outcomes without offering merge authorization",async()=>{
    vi.mocked(bridge.repository).mockResolvedValue({...repository,mode:"repo_collaborator"});
    vi.mocked(bridge.integrations).mockResolvedValue({project_id:project.project_id,mode:"repo_collaborator",generation:"policy-one",candidates:[{id:"pr",title:"Collaborator change",status:"pr_pending",pr_url:"https://github.com/fixture-owner/repository/pull/1"},{id:"queued",title:"Queued change",status:"awaiting_github_merge"},{id:"uncertain",title:"Uncertain change",status:"merge_outcome_unknown",error:"Remote result needs verification"}]});
    await render("repository");
    expect(host.textContent).toContain("pr pending");expect(host.textContent).toContain("awaiting github merge");expect(host.textContent).toContain("merge outcome unknown");
    expect(host.textContent).toContain("Remote result needs verification");
    expect(host.querySelector("a")?.getAttribute("href")).toBe("https://github.com/fixture-owner/repository/pull/1");
    expect(host.querySelector("input[type=checkbox]")).toBeNull();
    expect(host.textContent).not.toContain("Authorize selected merges");
    expect(host.textContent).not.toContain("Refresh merge outcomes");
  });
});
