// SPDX-License-Identifier: MPL-2.0
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import type { AtlasSnapshot } from "./atlasModel";

export type RepositoryMode = "repo_owner" | "repo_collaborator" | "no_repo";
export interface ProjectRef { root: string; project_id: string; workspace_format: number; name: string; description: string; description_truncated?: boolean; import_source?: string | null; repository?: string | null; status?: string; import_error?: string; managed?: boolean; lifecycle?: string; repository_mode?: RepositoryMode }
export interface RepositorySnapshot {
  project_id: string; mode: RepositoryMode; source_kind: "external" | "managed-local";
  repository: string | null; base_branch: string; generation: string;
  github: {connected: boolean; state: string; account_login: string | null; full_name: string | null; role: string | null; can_push: boolean; can_open_pr: boolean; can_merge: boolean; error: string | null};
}
export interface RestoreInspection {
  project: ProjectRef; identified: boolean; status: string; needs_path: boolean;
  repository: string; source_kind: string; mode: RepositoryMode; local_head: string | null;
  remote_head: string | null; update_available: boolean; error: string | null; remote_error?: string;
  analysis_incomplete?: boolean;
}
export interface IntegrationCandidate {archived?: boolean; id: string; title: string; status: string; group_id?: string; base?: string; head?: string; candidate?: string; pr_url?: string | null; error?: string; checks?: Record<string, string | null>}
export interface IntegrationSnapshot {project_id: string; mode: RepositoryMode; generation: string; candidates: IntegrationCandidate[]; next_cursor?: number | null; total?: number}
export interface ProjectSummary { kind: string; empty: boolean; items: string[]; groups?: {id: string; title: string; status: string}[]; next_cursor?: number | null; truncated?: boolean }
export interface ProviderStatus { provider: string; available: boolean; command: string[] }
export type ModelTier = "High" | "Medium" | "Low";
export interface ProviderSettingsSnapshot {
  operation_id?: string | null;
  preferred_provider: string | null; selected_provider: string | null; generation: string | null;
  providers: {provider: string; installed: boolean; entrypoint: string | null; error: string | null}[];
  account: {project_access: boolean; state: "signed_out" | "paid" | "ineligible" | "unknown" | "stale";
    reason: string; provider: string | null; generation: string | null; checked_at: number | null; expires_at: number | null; plan: string | null};
  project_access: boolean; execution_allowed: boolean;
  models: {id: string; label: string; reasoning_efforts: string[]; default_effort: string | null; is_default: boolean}[];
  tiers: Record<ModelTier, {model: string | null; reasoning_effort: string | null; recommended_model: string | null}>;
  usage: {label: string; used_percent: number | null; remaining_percent: number | null; window_minutes: number | null; resets_at: number | null; model_id: string | null}[];
}
export interface RunRef { run_id: string; project_id: string; engine?: boolean }
export interface GuiOperation {
  operation_id: string; kind: "create" | "import" | "conversation" | "execute" | "action" | "provider" | "lifecycle" | "repository" | "integration";
  status: "STARTING" | "RUNNING" | "SUCCEEDED" | "FAILED" | "CANCELLED" | "INTERRUPTED";
  phase: string; project: ProjectRef | null; run: RunRef | null;
  message?: string; error?: string; cancel_requested?: boolean; progress_percent?: number;
  result?: { message?: string; applied_count?: number; integrated_paths?: string[]; discarded?: string; cancelled?: string; login_url?: string; user_code?: string; provider?: string; action?: string; project_id?: string; source_updated?: boolean; analysis_incomplete?: boolean; retained_project?: ProjectRef; inspection?: RestoreInspection; repository?: RepositorySnapshot; integration?: {status: string; groups: IntegrationCandidate[]} };
}
export interface ChatMessage { role: "user" | "assistant"; text: string; status?: string; error?: string; operation_id?: string; run_id?: string; truncated?: boolean }
export interface Conversation { conversation_id: string; kind: "main" | "project"; project: ProjectRef | null; messages: ChatMessage[]; omitted: number }
export interface RunStatus { archived?: boolean; archive_reason?: string | null; run_id: string; status: GuiOperation["status"]; integrated: boolean; error: string | null; output_tail?: string; engine?: boolean }
export interface EngineIdea { id: string; title: string; description: string }
export interface EngineGroup { id: string; idea_id: string; title: string; worktree: string; status: string }
export interface EngineTask { id: string; group_id: string; title: string; description: string; acceptance: string; position: number; status: string }
export interface EngineStatus {
  project_id: string; root: string; ideas: EngineIdea[]; groups: EngineGroup[]; tasks: EngineTask[];
  runs: { id: string; status: string; created_at: string; finished_at: string | null }[];
  detail_counts: Record<string, number>; details_truncated: boolean;
}
export interface TokenCounts {
  input_tokens: number | null; output_tokens: number | null;
  cached_tokens: number | null; reasoning_tokens: number | null;
}
export interface TokenTotals extends TokenCounts { total_tokens: number | null; calls: number; partial_calls: number }
export interface UsageObservation extends TokenCounts {
  request_id: string; provider: string; model: string | null; session_id: string | null;
  source: "reported" | "estimated" | "unknown"; scope: "call" | "run" | "session";
  agent_run_id: string | null; operation_id: string;
}
export interface EngineUsage {
  call_count: number; reported: TokenTotals; estimated: TokenTotals;
  unknown_calls: number; summaries: UsageObservation[]; complete: boolean;
}
export interface EngineOperation {
  project_id: string; run_id: string; group_id: string | null; task_id: string | null;
  attempt_id: string | null; agent_run_id: string | null;
  operation_id: string; parent_operation_id: string | null; execution_owner: string; owner_epoch: string;
  kind: string; name: string | null; status: string;
  started_at: number | null; ended_at: number | null; started_ns: number | null; ended_ns: number | null;
  clock_domain: string; end_clock_domain: string | null;
  duration_seconds: number | null; own_seconds: number | null;
}
export interface EngineReport {
  run_id: string; project_id: string | null; elapsed_seconds: number | null; work_seconds: number;
  operations: EngineOperation[];
  agents: { agent_run_id: string; work_seconds: number; usage: EngineUsage; own_usage: EngineUsage; inclusive_usage: EngineUsage }[];
  usage: EngineUsage;
  budget: { tokens: number; reported_percent: number | null; estimated_percent: number | null } | null;
  health: {
    dropped: number; storage_errors: number; rejected: number; conflicts: number;
    queued: number; pending: number; closed: boolean; unclosed_collectors: number;
    complete: boolean; healthy: boolean;
  };
  coverage: { complete: boolean; usage_complete: boolean; historical_tail: "unknown" | "observed" };
  by_kind: Record<string, { seconds: number; unknown: number }>;
  observation_cutoff: number;
  detail_counts: Record<string, number>; details_truncated: boolean;
}
export interface ProductUpdateStatus {
  operation_id: string | null; installed_version: string; candidate_version: string | null;
  phase: "IDLE" | "UNSUPPORTED" | "CHECKING" | "AVAILABLE" | "NO_UPDATE" | "STAGING" | "READY" | "WAITING_FOR_EXIT" | "INSTALLING" | "SUCCEEDED" | "ROLLED_BACK" | "RECOVERY_REQUIRED" | "FAILED" | "BUSY";
  progress: number; message: string; error: { code: string; message: string } | null; can_start: boolean; can_finish: boolean;
}
export type BackendSnapshot = { desktop: { version: string; identifier: string } } & (
  { connection: "ready"; handshake: { protocol_version: number; version: string; methods: string[] }; providers: { providers: ProviderStatus[] } } |
  { connection: "unavailable" | "disconnected"; error?: string; failure_origin?: string }
);
let pending: Promise<unknown> = Promise.resolve();
function request<T>(method: string, params: object): Promise<T> {
  const result = pending.then(() => invoke<T>("workspace_request", { method, params }));
  pending = result.catch(() => undefined);
  return result;
}
async function gui<T>(method: string, params: object): Promise<T> {
  const reply = await request<{ ok: boolean; value: T; error?: string }>(method, params);
  if (!reply.ok) throw new Error(reply.error || "The requested operation could not be completed.");
  return reply.value;
}
async function atlas(): Promise<AtlasSnapshot> {
  type Page = AtlasSnapshot & { next_cursor?: number | null; revision?: string; changed?: boolean };
  for (let attempt = 0; attempt < 3; attempt++) {
    let page = await gui<Page>("gui.atlas", {});
    const revision = page.revision;
    const projects = new Map(page.projects.map(project => [project.project_id, project]));
    const cursors = new Set<number>();
    let changed = false;
    while (page.next_cursor !== null && page.next_cursor !== undefined) {
      if (cursors.has(page.next_cursor)) throw new Error("Project list changed while loading. Try again.");
      cursors.add(page.next_cursor);
      page = await gui<Page>("gui.atlas", {cursor:page.next_cursor,...(revision ? {revision} : {})});
      if (page.changed || page.revision !== revision) { changed = true; break; }
      for (const project of page.projects) projects.set(project.project_id, project);
    }
    if (!changed) return {projects:[...projects.values()],base:page.base,capacity:page.capacity,...(page.reserved_slots ? {reserved_slots:page.reserved_slots} : {})};
  }
  throw new Error("Project list changed while loading. Try again.");
}
export const bridge = {
  snapshot: () => invoke<BackendSnapshot>("backend_snapshot"),
  restart: () => invoke<BackendSnapshot>("restart_backend"),
  selectProjectDirectory: () => invoke<string | null>("select_project_directory"),
  selectProviderExecutable: () => invoke<string | null>("select_provider_executable"),
  providerSettings: () => gui<ProviderSettingsSnapshot>("gui.providers.get", {}),
  providerConnect: (provider: string, executable?: string) => gui<GuiOperation>("gui.provider.connect", {provider, ...(executable ? {executable} : {})}),
  providerRefresh: (provider?: string) => gui<GuiOperation>("gui.provider.refresh", provider ? {provider} : {}),
  providerDisconnect: () => gui<ProviderSettingsSnapshot>("gui.provider.disconnect", {}),
  providerSetModel: (provider: string, tier: ModelTier, model: string, reasoning_effort: string | null, generation: string | null) => gui<ProviderSettingsSnapshot>("gui.provider.models.set", {provider,tier,model,reasoning_effort,generation}),
  projects: () => gui<{projects: (ProjectRef & { available: boolean })[]; base: string}>("gui.projects", {}),
  atlas,
  createProject: (name: string, description: string, provider?: string, repository?: string, atlas_slot?: number, repository_mode?: RepositoryMode) => gui<GuiOperation>("gui.create", { name, description, ...(provider ? {provider} : {}), ...(repository ? {repository} : {}), ...(atlas_slot === undefined ? {} : {atlas_slot}), ...(repository_mode ? {repository_mode} : {}) }),
  openProject: (path: string) => gui<ProjectRef>("gui.open", { path }),
  importProject: (path: string, description = "", provider?: string, atlas_slot?: number, repository_mode?: RepositoryMode) => gui<{project?: ProjectRef; operation?: GuiOperation}>("gui.import", { path, description, ...(provider ? {provider} : {}), ...(atlas_slot === undefined ? {} : {atlas_slot}), ...(repository_mode ? {repository_mode} : {}) }),
  trash: (cursor = 0, revision?: string) => gui<{projects: ProjectRef[]; total: number; next_cursor: number | null; revision: string; changed?: boolean}>("gui.trash", {cursor, ...(revision ? {revision} : {})}),
  lifecycle: (project: ProjectRef, action: "trash" | "inspect" | "restore" | "purge", options: {strategy?: "maintain" | "update"; repository?: string; atlas_slot?: number} = {}) => gui<GuiOperation>("gui.lifecycle", {project, action, ...options}),
  repository: (project: ProjectRef) => gui<RepositorySnapshot>("gui.repository.get", {project}),
  repositoryAction: (project: ProjectRef, action: "configure" | "verify" | "connect", mode?: RepositoryMode) => gui<GuiOperation>("gui.repository.action", {project, action, ...(mode ? {mode} : {})}),
  integrations: (project: ProjectRef, cursor?: number) => gui<IntegrationSnapshot>("gui.integrations.get", {project,...(cursor === undefined ? {} : {cursor})}),
  reconcileIntegrations: (project: ProjectRef, candidate_ids?: string[]) => gui<GuiOperation>("gui.integrations.reconcile", {project,...(candidate_ids ? {candidate_ids} : {})}),
  authorizeIntegrations: (project: ProjectRef, candidate_ids: string[]) => gui<GuiOperation>("gui.integrations.authorize", {project, candidate_ids}),
  retryImport: (project: ProjectRef, provider?: string) => gui<{project?: ProjectRef; operation?: GuiOperation}>("gui.import", {path: project.root, action: "retry", project, ...(provider ? {provider} : {})}),
  discardImport: (project: ProjectRef) => gui<{project?: ProjectRef; operation?: GuiOperation; discarded?: string; message?: string}>("gui.import", {path: project.root, action: "discard", project}),
  operation: (operation_id: string) => gui<GuiOperation>("gui.operation.get", { operation_id }),
  cancelOperation: (operation_id: string) => gui<GuiOperation>("gui.operation.cancel", { operation_id }),
  conversation: (project: ProjectRef | null) => gui<Conversation>("gui.conversation.open", { project }),
  conversationGet: (conversation_id: string) => gui<Conversation>("gui.conversation.get", { conversation_id }),
  send: (conversation_id: string, message: string, provider: string) => gui<GuiOperation>("gui.conversation.send", { conversation_id, message, provider }),
  output: (conversation_id: string, run_id: string, cursor: number) => gui<{text: string; cursor: number; complete: boolean}>("gui.conversation.output", { conversation_id, run_id, cursor }),
  summary: (project: ProjectRef, kind: "ideas" | "tasks", cursor?: number) => gui<ProjectSummary>("gui.summary", { project, kind, ...(cursor === undefined ? {} : {cursor}) }),
  addIdea: (project: ProjectRef, title: string, description = "") => gui<EngineIdea>("gui.idea.add", {project, title, description}),
  execute: (project: ProjectRef, provider: string, group_ids?: string[]) => gui<{empty: boolean; message?: string; operation?: GuiOperation}>("gui.execute", { project, provider, ...(group_ids === undefined ? {} : {group_ids}) }),
  run: (project: ProjectRef, run_id: string) => gui<RunStatus>("gui.run.get", { project, run_id }),
  runs: (project: ProjectRef) => gui<{runs: (RunStatus & {skill: string})[]}>("gui.runs", { project }),
  runAction: (project: ProjectRef, run_id: string, action: "apply" | "discard" | "cancel", summary = "") => gui<GuiOperation>("gui.run.action", { project, run_id, action, summary }),
  providerConfigure: (provider: string, command: string[]) => gui<{providers: ProviderStatus[]}>("gui.provider.configure", { provider, command }),
  engineStatus: (root: string) => request<EngineStatus>("engine.status", { root }),
  engineReport: (root: string, run_id: string, budget?: number) => request<EngineReport>("engine.report", {
    root, run_id, ...(budget === undefined ? {} : { budget }),
  }),
  updateCheck: () => request<ProductUpdateStatus>("update.check", {}),
  updateStart: (operation_id: string) => request<ProductUpdateStatus>("update.start", { operation_id }),
  updateStatus: (operation_id?: string) => request<ProductUpdateStatus>("update.status", operation_id ? { operation_id } : {}),
  updateFinish: (operationId: string) => invoke<ProductUpdateStatus>("finish_update", { operationId }),
  onDisconnect: (handler: () => void) => listen<{method: string}>("backend-lifecycle", ({payload}) => {
    if (payload.method === "backend.disconnected" || payload.method === "system.stopping") handler();
  }),
};
