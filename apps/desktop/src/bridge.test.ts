// SPDX-License-Identifier: MPL-2.0
import { describe, expect, it, vi, beforeEach } from "vitest";
import { bridge, type ProjectRef } from "./bridge";
const { invoke } = vi.hoisted(() => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/core", () => ({ invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: vi.fn() }));
const project: ProjectRef = {root: "C:/original", project_id: "origin", workspace_format: 1, name: "Original", description: ""};
beforeEach(() => invoke.mockReset());
describe("current GUI contracts", () => {
  it("binds lifecycle, repository modes and candidate pages to explicit project identity", async () => {
    invoke.mockResolvedValue({ok:true,value:{}});
    await bridge.createProject("Local","Purpose",undefined,undefined,3,"no_repo");
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.create",params:{name:"Local",description:"Purpose",atlas_slot:3,repository_mode:"no_repo"}});
    await bridge.lifecycle(project,"restore",{strategy:"update",repository:"C:/Relinked",atlas_slot:3});
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.lifecycle",params:{project,action:"restore",strategy:"update",repository:"C:/Relinked",atlas_slot:3}});
    await bridge.integrations(project,42);
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.integrations.get",params:{project,cursor:42}});
    await bridge.authorizeIntegrations(project,["tested-candidate"]);
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.integrations.authorize",params:{project,candidate_ids:["tested-candidate"]}});
  });
  it("loads all Atlas projects and binds creation/import to the selected cell", async () => {
    invoke.mockResolvedValue({ok:true,value:{projects:[],base:"C:/Projects",capacity:48}});
    await bridge.atlas();
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.atlas",params:{}});
    await bridge.createProject("name","description",undefined,"C:/source",7);
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.create",params:{name:"name",description:"description",repository:"C:/source",atlas_slot:7}});
    await bridge.importProject("C:/source","Owner purpose","codex",8);
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.import",params:{path:"C:/source",description:"Owner purpose",provider:"codex",atlas_slot:8}});
  });
  it("retains reserved Atlas slots across a complete paginated snapshot", async () => {
    invoke.mockResolvedValueOnce({ok:true,value:{projects:[],reserved_slots:[3,7],base:"C:/Projects",capacity:48,next_cursor:1,revision:"reserved"}})
      .mockResolvedValueOnce({ok:true,value:{projects:[],reserved_slots:[3,7],base:"C:/Projects",capacity:48,next_cursor:null,revision:"reserved"}});
    expect(await bridge.atlas()).toEqual({projects:[],reserved_slots:[3,7],base:"C:/Projects",capacity:48});
  });
  it("collects bounded Atlas pages without losing overflow projects", async () => {
    const first = {...project,available:true,atlas_slot:0};
    const overflow = {...project,project_id:"retained-overflow",available:false,atlas_slot:null};
    invoke.mockResolvedValueOnce({ok:true,value:{projects:[first],base:"C:/Projects",capacity:48,next_cursor:1,total:2,revision:"stable"}})
      .mockResolvedValueOnce({ok:true,value:{projects:[overflow],base:"C:/Projects",capacity:48,next_cursor:null,total:2,revision:"stable"}});
    expect(await bridge.atlas()).toEqual({projects:[first,overflow],base:"C:/Projects",capacity:48});
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.atlas",params:{cursor:1,revision:"stable"}});
  });
  it("restarts Atlas pagination when catalog membership changes between pages", async () => {
    const old = {...project,project_id:"old-project",available:true,atlas_slot:0};
    const current = {...project,project_id:"current-project",available:true,atlas_slot:1};
    invoke.mockResolvedValueOnce({ok:true,value:{projects:[old],base:"C:/Projects",capacity:48,next_cursor:1,revision:"old"}})
      .mockResolvedValueOnce({ok:true,value:{projects:[],base:"C:/Projects",capacity:48,next_cursor:null,revision:"current",changed:true}})
      .mockResolvedValueOnce({ok:true,value:{projects:[current],base:"C:/Projects",capacity:48,next_cursor:null,revision:"current"}});
    expect(await bridge.atlas()).toEqual({projects:[current],base:"C:/Projects",capacity:48});
    expect(invoke).toHaveBeenCalledTimes(3);
  });
  it("uses native provider selection and account-aware model settings", async () => {
    invoke.mockResolvedValue(null);
    expect(await bridge.selectProviderExecutable()).toBeNull();
    expect(invoke).toHaveBeenLastCalledWith("select_provider_executable");
    invoke.mockResolvedValue({ok:true,value:{}});
    await bridge.providerSettings();
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.providers.get",params:{}});
    await bridge.providerConnect("codex");
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.provider.connect",params:{provider:"codex"}});
    await bridge.providerConnect("gemini","C:/Tools/gemini.js");
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.provider.connect",params:{provider:"gemini",executable:"C:/Tools/gemini.js"}});
    await bridge.providerRefresh("codex");
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.provider.refresh",params:{provider:"codex"}});
    await bridge.providerSetModel("codex","High","canonical-model",null,"generation-one");
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.provider.models.set",params:{provider:"codex",tier:"High",model:"canonical-model",reasoning_effort:null,generation:"generation-one"}});
    await bridge.providerDisconnect();
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.provider.disconnect",params:{}});
  });
  it("preserves native picker cancellation", async () => {
    invoke.mockResolvedValue(null);
    expect(await bridge.selectProjectDirectory()).toBeNull();
    expect(invoke).toHaveBeenCalledWith("select_project_directory");
  });
  it("propagates bounded GUI failures without successful project results", async () => {
    invoke.mockResolvedValue({ok: false, error: "Destination already exists"});
    await expect(bridge.createProject("name", "description", "local")).rejects.toThrow("Destination already exists");
  });
  it("binds Apply and Discard to the original project/run", async () => {
    invoke.mockResolvedValue({ok: true, value: {operation_id: "operation"}});
    await bridge.runAction(project, "run", "apply");
    expect(invoke).toHaveBeenLastCalledWith("workspace_request", {method: "gui.run.action", params: {project, run_id: "run", action: "apply", summary: ""}});
    await bridge.runAction(project, "run", "discard", "Retained outcome");
    expect(invoke).toHaveBeenLastCalledWith("workspace_request", {method: "gui.run.action", params: {project, run_id: "run", action: "discard", summary: "Retained outcome"}});
  });
  it("keeps merge reconciliation separate from authorization and bound to the project", async () => {
    invoke.mockResolvedValue({ok:true,value:{operation_id:"reconcile"}});
    await bridge.reconcileIntegrations(project);
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.integrations.reconcile",params:{project}});
    await bridge.reconcileIntegrations(project,["pending"]);
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.integrations.reconcile",params:{project,candidate_ids:["pending"]}});
  });
  it("uses conversation identity/cursor and retains separate Update finish", async () => {
    invoke.mockResolvedValue({ok: true, value: {}});
    await bridge.output("conversation-A", "run-A", 3);
    expect(invoke).toHaveBeenLastCalledWith("workspace_request", {method: "gui.conversation.output", params: {conversation_id: "conversation-A", run_id: "run-A", cursor: 3}});
    await bridge.updateFinish("a".repeat(32));
    expect(invoke).toHaveBeenLastCalledWith("finish_update", {operationId: "a".repeat(32)});
  });
  it("passes managed import descriptions, recovery identity and selected groups", async () => {
    invoke.mockResolvedValue({ok:true,value:{}});
    await bridge.createProject("name","description");
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.create",params:{name:"name",description:"description"}});
    await bridge.importProject("C:/source","Owner purpose","local");
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.import",params:{path:"C:/source",description:"Owner purpose",provider:"local"}});
    await bridge.retryImport(project,"local");
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.import",params:{path:project.root,project,action:"retry",provider:"local"}});
    await bridge.discardImport(project);
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.import",params:{path:project.root,project,action:"discard"}});
    await bridge.execute(project,"local",["group-b"]);
    expect(invoke).toHaveBeenLastCalledWith("workspace_request",{method:"gui.execute",params:{project,provider:"local",group_ids:["group-b"]}});
  });
});

describe("read-only core reports", () => {
  it("keeps module loading inert and returns plain engine status", async () => {
    vi.resetModules();
    const { bridge: isolatedBridge } = await import("./bridge");
    expect(invoke).not.toHaveBeenCalled();
    const status = {project_id: "core-project", root: "C:/core", ideas: [], groups: [], tasks: [], runs: []};
    invoke.mockResolvedValue(status);
    expect(await isolatedBridge.engineStatus("C:/core")).toEqual(status);
    expect(invoke).toHaveBeenCalledTimes(1);
    expect(invoke).toHaveBeenCalledWith("workspace_request", {
      method: "engine.status", params: {root: "C:/core"},
    });
  });

  it("binds reports to the requested root/run and preserves explicit budgets", async () => {
    const report = {run_id: "core-run", project_id: "core-project", elapsed_seconds: null};
    invoke.mockResolvedValue(report);
    expect(await bridge.engineReport("C:/core", "core-run")).toEqual(report);
    expect(invoke).toHaveBeenLastCalledWith("workspace_request", {
      method: "engine.report", params: {root: "C:/core", run_id: "core-run"},
    });
    await bridge.engineReport("C:/original", "original-run", 0);
    expect(invoke).toHaveBeenLastCalledWith("workspace_request", {
      method: "engine.report", params: {root: "C:/original", run_id: "original-run", budget: 0},
    });
    await bridge.engineReport("C:/original", "original-run", 5000);
    expect(invoke).toHaveBeenLastCalledWith("workspace_request", {
      method: "engine.report", params: {root: "C:/original", run_id: "original-run", budget: 5000},
    });
  });

  it("propagates read failures without dispatching work or fabricating a report", async () => {
    invoke.mockRejectedValueOnce(new Error("Unknown engine run."));
    const outcome = await bridge.engineReport("C:/core", "missing").then(
      () => ({ succeeded: true, message: "" }),
      (error: Error) => ({ succeeded: false, message: error.message }),
    );
    expect(outcome).toEqual({ succeeded: false, message: "Unknown engine run." });
    expect(invoke).toHaveBeenCalledTimes(1);
    expect(invoke).toHaveBeenCalledWith("workspace_request", {
      method: "engine.report", params: {root: "C:/core", run_id: "missing"},
    });
  });
});
