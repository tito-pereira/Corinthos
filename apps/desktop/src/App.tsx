// SPDX-License-Identifier: MPL-2.0
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { bridge, type BackendSnapshot, type Conversation, type GuiOperation, type ProjectRef, type ProjectSummary, type ProviderSettingsSnapshot, type ModelTier, type RunStatus, type RepositoryMode } from "./bridge";
import { ConversationView } from "./ConversationView";
import { ProductUpdate } from "./ProductUpdate";
import { Definitions } from "./Definitions";
import { AtlasCanvas } from "./AtlasCanvas";
import { DeleteProject, RestoreProject, RepositoryProject, modeLabels, type RestoreDraft } from "./ProjectManagement";
import { ATLAS_CAPACITY, type AtlasProject } from "./atlasModel";
import reference from "./assets/atlas/wordmark.png";
import loadingCircle from "./assets/atlas/loading-circle.png";
import settingsIcon from "./assets/atlas/settings-icon.png";

const active = (status?: string) => status === "STARTING" || status === "RUNNING";
const errorText = (error: unknown) => error instanceof Error ? error.message : String(error);
const darkModeKey = "corinthos-dark-mode";
function savedDarkMode() {
  try { return localStorage.getItem(darkModeKey) === "true"; }
  catch { return false; }
}
type ModalState = null | "slot" | "create" | "import" | "execute" | "update" | "ideas" | "tasks" | "discard" | "delete" | "restore" | "repository";
type Recent = AtlasProject;
type RunTarget = { project: ProjectRef; run_id: string };
type ProjectOperationOrigin = {scope: string; modal: ModalState; generation: number; requestId?: string; background?: boolean; cancelRequested?: boolean};
type ImportStartFailure = {error: string} & ({kind: "new"; path: string; description: string; mode: RepositoryMode | ""; slot?: number} | {kind: "retry"; project: ProjectRef});
type ProjectDraft = Omit<Extract<ImportStartFailure,{kind:"new"}>,"error"> | Omit<Extract<ImportStartFailure,{kind:"retry"}>,"error"> | {kind:"create";name:string;description:string;repository:string;mode:RepositoryMode|"";slot?:number} | ({kind:"lifecycle"} & RestoreDraft);
type ProjectRequest = {id:string;origin:ProjectOperationOrigin;draft:ProjectDraft;status:"starting"|"cancelling"|"accepted"|"failed";operationId?:string;error?:string};

function panelTitle(name: string) {
  const letters = Array.from(new Intl.Segmenter(undefined,{granularity:"grapheme"}).segment(name),item=>item.segment);
  return letters.length > 32 ? letters.slice(0,31).join("") + "…" : name;
}

function ImportProgress({operation, starting = false, cancelling = false}: {operation?: GuiOperation; starting?: boolean; cancelling?: boolean}) {
  const running = starting || active(operation?.status);
  const percent = operation?.progress_percent ?? (operation?.status === "SUCCEEDED" ? 100 : 0);
  return <div className="import-progress" role="status"><span>{cancelling || operation?.cancel_requested ? "Cancellation pending" : operation?.phase || "Preparing import"}</span><span className="import-progress-value" role="progressbar" aria-label="Import progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} aria-busy={running}><img className={running ? "import-spinner spinning" : "import-spinner"} src={loadingCircle} alt="" aria-hidden="true" />{percent}%</span></div>;
}

function Modal({ title, children, onClose }: { title: string; children: ReactNode; onClose: () => void }) {
  const panel = useRef<HTMLElement>(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const node = panel.current;
    (node?.querySelector<HTMLElement>("input, textarea") || node?.querySelector<HTMLElement>("button"))?.focus();
    function keys(event: KeyboardEvent) {
      if (event.key === "Escape") { event.preventDefault(); close.current(); }
      if (event.key === "Tab" && node) {
        const controls = Array.from(node.querySelectorAll<HTMLElement>("button:not(:disabled), input:not(:disabled), textarea:not(:disabled), select:not(:disabled), [tabindex='0']"));
        const first = controls[0], last = controls.at(-1);
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
      }
    }
    document.addEventListener("keydown", keys);
    return () => { document.removeEventListener("keydown", keys); previous?.focus(); };
  }, []);
  return <div className="overlay"><section ref={panel} className="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title">
    <header><h2 id="modal-title">{title}</h2><button type="button" className="close" aria-label="Close dialog" onClick={onClose}>×</button></header>
    {children}
  </section></div>;
}

export function App() {
  const atlasShell = useRef<HTMLDivElement>(null);
  const [darkMode, setDarkMode] = useState(savedDarkMode);
  useLayoutEffect(() => {
    document.documentElement.dataset.corinthosTheme = darkMode ? "dark" : "light";
    try { localStorage.setItem(darkModeKey, String(darkMode)); } catch { /* Storage can be unavailable; the current window still changes theme. */ }
    return () => { delete document.documentElement.dataset.corinthosTheme; };
  }, [darkMode]);
  const [backend, setBackend] = useState<BackendSnapshot | null>(null);
  const [project, setProject] = useState<ProjectRef | null>(null);
  const [providerSettings, setProviderSettings] = useState<ProviderSettingsSnapshot | null>(null);
  const [showDefinitions, setShowDefinitions] = useState(false);
  const [providerOperationId,setProviderOperationId] = useState("");
  const [providerRequesting,setProviderRequesting] = useState(false);
  const [modelSaving,setModelSaving] = useState(false);
  const [clock,setClock] = useState(Date.now()/1000);
  const providerRequest = useRef(0);
  const providerStarting = useRef(false);
  const providerOrigins = useRef<Record<string,number>>({});
  const accessState = useRef<{settings:ProviderSettingsSnapshot|null;provider:string;checking:boolean}>({settings:null,provider:"",checking:false});
  const [provider, setProvider] = useState("");
  const [recent, setRecent] = useState<Recent[]>([]);
  const [serverReservedSlots,setServerReservedSlots] = useState<number[]>([]);
  const [base, setBase] = useState("");
  const [selectedSlot, setSelectedSlot] = useState<number>();
  const [trashStatus, setTrashStatus] = useState<{total: number; loading: boolean; error: string}>({total:0,loading:true,error:""});
  const trashRequest = useRef(0);
  const [repositoryMode, setRepositoryMode] = useState<RepositoryMode | "">("");
  const [managementProject, setManagementProject] = useState<ProjectRef | null>(null);
  const [showRecent, setShowRecent] = useState(false);
  const [modal, setModalState] = useState<ModalState>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [picking, setPicking] = useState(false);
  const [conversations, setConversations] = useState<Record<string, Conversation>>({});
  const [currentConversation, setCurrentConversation] = useState("");
  const [operations, setOperations] = useState<Record<string, GuiOperation>>({});
  const [runStatuses, setRunStatuses] = useState<Record<string, RunStatus & {discarded?: boolean}>>({});
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [repository, setRepository] = useState("");
  const [importPath, setImportPath] = useState("");
  const [importDescription, setImportDescription] = useState("");
  const [importRecoveries,setImportRecoveries] = useState<Record<string,{project:ProjectRef;error:string}>>({});
  const requests = useRef<Record<string,ProjectRequest>>({});
  const [projectRequests,setProjectRequests] = useState(requests.current);
  const requestSequence = useRef(0);
  const [viewedRequestId,setViewedRequestId] = useState("");
  const viewedRequest = projectRequests[viewedRequestId];
  const importStart = viewedRequest && ["starting","cancelling"].includes(viewedRequest.status) && ["new","retry"].includes(viewedRequest.draft.kind) ? viewedRequest.status : "idle";
  const failedImportStart = viewedRequest?.status === "failed" && (viewedRequest.draft.kind === "new" || viewedRequest.draft.kind === "retry") ? {...viewedRequest.draft,error:viewedRequest.error || "Import request failed."} : null;
  const viewingFailedStart = Boolean(failedImportStart);
  const importViewId = viewedRequest?.operationId || "";
  const creationId = viewedRequest?.operationId && active(operations[viewedRequest.operationId]?.status) ? viewedRequest.operationId : "";
  const creationBusy = Boolean(creationId) || Boolean(viewedRequest && ["starting","cancelling"].includes(viewedRequest.status));
  const [summary, setSummary] = useState<ProjectSummary | null>(null);
  const [summaryProject, setSummaryProject] = useState("");
  const [summaryOrigin, setSummaryOrigin] = useState<{project: ProjectRef; kind: "ideas" | "tasks"} | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [editingIdea, setEditingIdea] = useState(false);
  const [ideaTitle, setIdeaTitle] = useState("");
  const [ideaDescription, setIdeaDescription] = useState("");
  const [savingIdea, setSavingIdea] = useState(false);
  const ideaRequest = useRef(false);
  const [executionProject, setExecutionProject] = useState<ProjectRef | null>(null);
  const [selectedGroups, setSelectedGroups] = useState<string[]>([]);
  const [discardTarget, setDiscardTarget] = useState<RunTarget | null>(null);
  const [discardSummary, setDiscardSummary] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const state = useRef({ conversations, operations, runStatuses, project, modal });
  state.current = { conversations, operations, runStatuses, project, modal };
  const scope = useRef("main");
  const navigationGeneration = useRef(0);
  const modalGeneration = useRef(0);
  const polling = useRef(false);
  const mounted = useRef(true);
  const streams = useRef<Record<string, { cursor: number; text: string; complete: boolean }>>({});
  const retiredRuns = useRef(new Set<string>());
  const projectOperationOrigins = useRef<Record<string, ProjectOperationOrigin>>({});
  const ready = backend?.connection === "ready";

  function hasProjectAccess() {
    const value=accessState.current;
    return Boolean(value.settings?.project_access && value.provider===value.settings.selected_provider && !value.checking && (value.settings.account.expires_at===null || Date.now()/1000<value.settings.account.expires_at));
  }
  const projectAccess=ready && hasProjectAccess();
  useEffect(() => {
    const shell = atlasShell.current;
    const scene = shell?.querySelector<HTMLElement>(".atlas-scene");
    const dock = shell?.querySelector<HTMLElement>(".atlas-chat-dock");
    if (!shell) return;
    function clear() {
      shell!.style.removeProperty("--atlas-tools-clearance");
      shell!.style.removeProperty("--atlas-footer-bottom");
      shell!.style.removeProperty("--atlas-panel-bottom");
    }
    if (!scene || !dock) { clear(); return; }
    function alignControls() {
      const toolbar = dock!.querySelector<HTMLElement>("[data-composer-toolbar]");
      const composer = dock!.querySelector<HTMLElement>("form[aria-label='Send a message']");
      if (!toolbar || !composer) { clear(); return; }
      const sceneBottom = scene!.getBoundingClientRect().bottom;
      const toolbarTop = toolbar.getBoundingClientRect().top;
      const shellBottom = shell!.getBoundingClientRect().bottom;
      const composerBottom = composer.getBoundingClientRect().bottom;
      if (!sceneBottom || !toolbarTop || !shellBottom || !composerBottom) return;
      shell!.style.setProperty("--atlas-tools-clearance", `${Math.ceil(sceneBottom - toolbarTop + 12)}px`);
      shell!.style.setProperty("--atlas-footer-bottom", `${Math.max(0, Math.ceil(shellBottom - composerBottom))}px`);
      const zoom = scene!.querySelector<HTMLElement>("[data-atlas-control]");
      if (zoom) shell!.style.setProperty("--atlas-panel-bottom", `${Math.max(0,Math.ceil(shellBottom - zoom.getBoundingClientRect().top + 12))}px`);
    }
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(alignControls);
    observer?.observe(scene); observer?.observe(dock);
    const zoom = scene.querySelector<HTMLElement>("[data-atlas-control]");
    if (zoom) observer?.observe(zoom);
    window.addEventListener("resize", alignControls);
    alignControls();
    return () => { observer?.disconnect(); window.removeEventListener("resize", alignControls); };
  }, [showDefinitions, currentConversation, projectAccess]);
  const executionAllowed=projectAccess && Boolean(providerSettings?.execution_allowed);
  const providerOperation=operations[providerOperationId];
  const providerPending=providerRequesting || active(providerOperation?.status);
  function applyProviderSettings(value:ProviderSettingsSnapshot|null,adopt?:"selected_provider"|"preferred_provider") {
    accessState.current.settings=value;
    setProviderSettings(value);
    if(adopt && value){const selected=value[adopt]||"";accessState.current.provider=selected;setProvider(selected);}
  }
  function chooseProvider(value:string) {
    navigationGeneration.current++;
    providerRequest.current++;
    accessState.current.provider=value;
    accessState.current.checking=false;
    setProvider(value);setError("");setProviderOperationId("");
    if(providerOperation && active(providerOperation.status)) void cancelProviderOperation(providerOperation.operation_id);
  }
  async function loadProviderSettings(request=providerRequest.current,adopt?:"selected_provider"|"preferred_provider") {
    const value=await bridge.providerSettings();
    if(!mounted.current || request!==providerRequest.current)return null;
    applyProviderSettings(value,adopt);
    return value;
  }
  async function trackProviderOperation(value:GuiOperation) {
    rememberOperation(value);
    if(active(value.status))return;
    const request=providerOrigins.current[value.operation_id];
    delete providerOrigins.current[value.operation_id];
    if(request!==providerRequest.current)return;
    accessState.current.checking=false;
    setProviderRequesting(true);
    try {
      const settings=await loadProviderSettings(request,"selected_provider");
      if(!mounted.current || request!==providerRequest.current)return;
      if(value.status==="FAILED")setError(value.error || "Provider connection failed.");
      if(settings?.project_access)await readRecents();
    } catch(failure){if(request===providerRequest.current)applyProviderSettings(null);throw failure;}
    finally {if(mounted.current && request===providerRequest.current)setProviderRequesting(false);}
  }
  async function cancelProviderOperation(identity:string) {
    try {await trackProviderOperation(await bridge.cancelOperation(identity));}
    catch(failure){if(mounted.current)setError(errorText(failure));}
  }
  async function startProvider(login:boolean,executable?:string,selected=accessState.current.provider) {
    if(!selected || providerStarting.current)return;
    const request=++providerRequest.current;
    providerStarting.current=true;setProviderRequesting(true);accessState.current.checking=true;setError("");
    try {
      const op=await (login?bridge.providerConnect(selected,executable):bridge.providerRefresh(selected));
      rememberOperation(op);
      if(!mounted.current || request!==providerRequest.current){if(active(op.status))await cancelProviderOperation(op.operation_id);return;}
      providerOrigins.current[op.operation_id]=request;
      setProviderOperationId(op.operation_id);
      if(!active(op.status))await trackProviderOperation(op);
    } catch(failure){if(mounted.current && request===providerRequest.current){accessState.current.checking=false;applyProviderSettings(null);setError(errorText(failure));}}
    finally {providerStarting.current=false;if(mounted.current)setProviderRequesting(false);}
  }
  async function disconnectProvider() {
    const request=++providerRequest.current;setError("");
    try {const value=await bridge.providerDisconnect();if(mounted.current && request===providerRequest.current){accessState.current.checking=false;applyProviderSettings(value);setProviderOperationId("");}}
    catch(failure){if(request===providerRequest.current)setError(errorText(failure));}
  }
  async function pickProvider() {
    const request=providerRequest.current;const selected=accessState.current.provider;
    try {const path=await bridge.selectProviderExecutable();if(path!==null && request===providerRequest.current && mounted.current)await startProvider(true,path,selected);}
    catch(failure){if(request===providerRequest.current)setError(errorText(failure));}
  }
  async function setModel(tier:ModelTier,model:string) {
    if(modelSaving || !providerSettings)return;
    const request=providerRequest.current;const selected=provider;
    setModelSaving(true);setError("");
    try {const value=await bridge.providerSetModel(selected,tier,model,null,providerSettings.generation);if(mounted.current && request===providerRequest.current)applyProviderSettings(value);}
    catch(failure){if(request===providerRequest.current)setError(errorText(failure));}
    finally {if(mounted.current)setModelSaving(false);}
  }

  function setModal(value: ModalState) {
    modalGeneration.current++;
    setSubmitting(false);
    setEditingIdea(false); setIdeaTitle(""); setIdeaDescription("");
    if (!["slot","create","import","restore"].includes(value || "")) setSelectedSlot(undefined);
    if (value === "create" || value === "import") setRepositoryMode("");
    if (value !== "create" && value !== "import" && value !== "restore") setViewedRequestId("");
    setModalState(value);
  }
  function projectOperationOrigin(): ProjectOperationOrigin {
    return {scope:scope.current,modal:state.current.modal,generation:modalGeneration.current};
  }
  function ownsProjectOrigin(origin: ProjectOperationOrigin) {
    return scope.current === origin.scope && modalGeneration.current === origin.generation;
  }
  function changeRequest(id:string, changes:Partial<ProjectRequest>) {
    if (!requests.current[id]) return;
    requests.current = {...requests.current,[id]:{...requests.current[id],...changes}};
    setProjectRequests(requests.current);
  }
  function forgetRequest(id:string) {
    const next = {...requests.current}; delete next[id]; requests.current=next; setProjectRequests(next);
  }
  function beginRequest(draft:ProjectDraft) {
    if (viewedRequest?.status === "failed" && ownsProjectOrigin(viewedRequest.origin) && JSON.stringify(viewedRequest.draft)===JSON.stringify(draft)) forgetRequest(viewedRequest.id);
    const id = `project-request-${++requestSequence.current}`;
    const origin = {...projectOperationOrigin(),requestId:id};
    const request:ProjectRequest = {id,origin,draft,status:"starting"};
    requests.current = {...requests.current,[id]:request}; setProjectRequests(requests.current);
    setViewedRequestId(id);
    return request;
  }
  function clearImportRecovery(identity:string) {
    setImportRecoveries(previous=>{const next={...previous};delete next[identity];return next;});
  }
  function busyImport(identity:string) {
    return Object.values(requests.current).some(request=>request.draft.kind === "retry" && request.draft.project.project_id === identity && requestBusy(request)) || Object.values(state.current.operations).some(op=>op.kind==="import" && op.project?.project_id===identity && active(op.status));
  }
  function requestBusy(request:ProjectRequest) {
    return ["starting","cancelling"].includes(request.status) || Boolean(request.operationId && (!state.current.operations[request.operationId] || active(state.current.operations[request.operationId]?.status)));
  }
  function busyProjectForm() {
    return Object.values(requests.current).some(request=>ownsProjectOrigin(request.origin) && requestBusy(request));
  }
  function rememberOperation(value: GuiOperation) {
    setOperations(previous => ({ ...previous, [value.operation_id]: value }));
  }
  function rememberManagementOperation(value: GuiOperation) {
    rememberOperation(value);
    if (!active(value.status)) void finishManagementOperation(value).catch(failure => setError(errorText(failure)));
  }
  async function readTrash() {
    const request = ++trashRequest.current;
    setTrashStatus(previous => ({...previous,loading:true,error:""}));
    try {
      const value = await bridge.trash();
      if (!Number.isInteger(value.total) || value.total < 0) throw new Error("Trash status could not be read. Try again.");
      if (mounted.current && request === trashRequest.current) setTrashStatus({total:value.total,loading:false,error:""});
    } catch (failure) { if (mounted.current && request === trashRequest.current) setTrashStatus({total:0,loading:false,error:errorText(failure)}); }
  }
  async function finishManagementOperation(value: GuiOperation) {
    if (value.status === "CANCELLED") { setNotice(value.error || "Project operation cancelled; retained data is available for retry."); return; }
    if (value.status !== "SUCCEEDED") { setError(value.error || "Project operation did not complete; retained data is available for retry."); return; }
    if (value.result?.action === "inspect") return;
    setNotice(value.message || value.result?.message || "Project operation completed.");
    if (value.kind === "lifecycle") {
      await Promise.all([readRecents(),readTrash()]);
      const deleted = value.result?.project_id;
      if (value.result?.action === "trash" && state.current.project?.project_id === deleted) {
        if (deleted) clearImportRecovery(deleted);
        await selectProject(null);
      }
    }
  }
  function openManagement(kind: "delete" | "repository") {
    if (!project || !hasProjectAccess()) return;
    setManagementProject(project); setError(""); setModal(kind);
  }
  function mergeConversation(value: Conversation) {
    value = { ...value, messages: value.messages.map(message => {
      const stream = message.run_id ? streams.current[value.conversation_id + ":" + message.run_id] : undefined;
      return stream?.text ? { ...message, text: stream.text, truncated: !stream.complete && message.truncated } : message;
    }) };
    setConversations(previous => ({ ...previous, [value.conversation_id]: value }));
    return value;
  }
  async function readRecents() {
    const value = await bridge.atlas();
    if (mounted.current) { setRecent(value.projects); setBase(value.base); setServerReservedSlots(value.reserved_slots || []); }
  }
  async function finishProjectOperation(value: GuiOperation) {
    const origin = projectOperationOrigins.current[value.operation_id];
    const ownsOrigin = Boolean(origin && ownsProjectOrigin(origin));
    const ownsModal = Boolean(ownsOrigin && origin?.modal && state.current.modal === origin.modal);
    if (ownsModal && (value.status === "SUCCEEDED" || value.status === "CANCELLED" || value.kind === "import")) setModal(null);
    const completionGeneration = modalGeneration.current;
    if (value.kind === "import" && value.status === "SUCCEEDED" && value.result?.discarded) {
      const discarded = value.result.discarded;
      clearImportRecovery(discarded);
      setNotice(value.message || value.result.message || "Incomplete import discarded; repository and authored content preserved.");
      await readRecents();
      if (state.current.project?.project_id === discarded) await selectProject(null);
    } else if (value.status === "SUCCEEDED" && value.project) {
      if (ownsOrigin && value.kind === "create") {setName(""); setDescription(""); setRepository("");}
      else if (ownsOrigin) {setImportPath(""); setImportDescription("");}
      clearImportRecovery(value.project!.project_id);
      setNotice(value.message || "Project ready.");
      await readRecents();
      if (ownsOrigin && !origin?.background && origin?.scope === scope.current && completionGeneration === modalGeneration.current && (ownsModal || state.current.modal === null)) await selectProject(value.project);
    } else if (value.kind === "import" && value.project) {
      setImportRecoveries(previous=>({...previous,[value.project!.project_id]:{project:value.project!,error:value.error || "Import incomplete."}}));
      await readRecents();
    } else if (value.status === "CANCELLED") { setNotice(value.error || "Cancelled."); }
    else setError(value.error || "Project operation failed.");
    delete projectOperationOrigins.current[value.operation_id];
  }
  async function trackProjectOperation(value: GuiOperation, origin: ProjectOperationOrigin) {
    projectOperationOrigins.current[value.operation_id] = origin;
    rememberOperation(value);
    if (origin.requestId) changeRequest(origin.requestId,{status:"accepted",operationId:value.operation_id});
    if (value.kind === "import" && !value.result?.discarded) {
      if (!ownsProjectOrigin(origin)) origin.background = true;
    }
    if (active(value.status) && (origin.cancelRequested || value.kind !== "import" && origin.modal && !ownsProjectOrigin(origin))) {
      try {
        const cancelled = await bridge.cancelOperation(value.operation_id);
        rememberOperation(cancelled);
        if (!active(cancelled.status)) await finishProjectOperation(cancelled);
      } catch (failure) { setNotice(`Project operation continues; cancellation failed: ${errorText(failure)}`); }
    } else if (!active(value.status)) await finishProjectOperation(value);
  }
  function reopenImport(request:ProjectRequest) {
    setError(""); setModal("import");
    setViewedRequestId(request.id);
    request.origin.scope=scope.current;request.origin.modal="import";request.origin.generation=modalGeneration.current;
    if (request.draft.kind === "new") {
      setImportPath(request.draft.path);setImportDescription(request.draft.description);setRepositoryMode(request.draft.mode);setSelectedSlot(request.draft.slot);
    }
  }
  async function cancelImport(operation?: GuiOperation, request = viewedRequest) {
    if (!operation && request && ["starting","cancelling"].includes(request.status)) { request.origin.cancelRequested=true;changeRequest(request.id,{status:"cancelling"});return; }
    if (!operation || operation.cancel_requested) return;
    try {
      const value = await bridge.cancelOperation(operation.operation_id);
      rememberOperation(value);
      if (!active(value.status)) await finishProjectOperation(value);
    } catch (failure) { setError(errorText(failure)); }
  }
  async function selectProject(selected: ProjectRef | null) {
    navigationGeneration.current++;
    if(selected && !hasProjectAccess()){setError(providerSettings?.account.reason || "Verify a paid provider account in Settings.");return;}
    setShowDefinitions(false);
    scope.current = selected?.project_id || "main";
    const requested = scope.current;
    setProject(selected); setShowRecent(false); setError(""); setCurrentConversation("");
    const value = await bridge.conversation(selected);
    if (!mounted.current) return;
    mergeConversation(value);
    if (scope.current === requested) setCurrentConversation(value.conversation_id);
    for (const message of value.messages) {
      if (message.operation_id && (message.run_id || active(message.status))) {
        try { rememberOperation(await bridge.operation(message.operation_id)); }
        catch { /* Retained runs are restored below even after bounded operation history expires. */ }
      }
    }
    if (selected) {
      const retained = await bridge.runs(selected);
      for (const run of retained.runs) {
        const identity = "saved-" + run.run_id;
        rememberOperation({operation_id: identity, kind: run.skill === "conversation" ? "conversation" : "execute", status: run.status, phase: "Retained run", project: selected, run: {run_id: run.run_id, project_id: selected.project_id, engine:run.engine}});
        setRunStatuses(previous => ({...previous, [selected.project_id + ":" + run.run_id]: run}));
      }
    }
  }
  function openDefinitions() {
    navigationGeneration.current++;
    setShowDefinitions(true); setError("");
  }
  async function backFromDefinitions() {
    navigationGeneration.current++;
    setShowDefinitions(false);
    if (!currentConversation) await selectProject(state.current.project);
  }
  async function connect(restart = false) {
    const navigation = navigationGeneration.current;
    setError("");
    try {
      const value = await (restart ? bridge.restart() : bridge.snapshot());
      if (!mounted.current) return;
      setBackend(value);
      if (value.connection === "ready") {
        const request=++providerRequest.current;
        const settings=await loadProviderSettings(request,"preferred_provider");
        if(!settings)return;
        if(settings?.operation_id){
          const op=await bridge.operation(settings.operation_id);
          if(!mounted.current || request!==providerRequest.current)return;
          providerOrigins.current[op.operation_id]=request;
          setProviderOperationId(op.operation_id);
          accessState.current.provider=settings.selected_provider || settings.preferred_provider || "";
          accessState.current.checking=active(op.status);
          setProvider(accessState.current.provider);
          await trackProviderOperation(op);
        }
        if(settings?.project_access && hasProjectAccess()){
          try { await readRecents(); } catch (failure) { setError(errorText(failure)); }
          if(mounted.current && request===providerRequest.current && navigation===navigationGeneration.current)await selectProject(state.current.project);
        }else if(!state.current.project && request===providerRequest.current && navigation===navigationGeneration.current)await selectProject(null);
        if(!settings?.operation_id && settings?.preferred_provider && (!settings.project_access || settings.account.expires_at!==null && settings.account.expires_at<=Date.now()/1000))void startProvider(false,undefined,settings.preferred_provider);
      } else setError(value.error || "The local backend is unavailable.");
    } catch (failure) { if (mounted.current) setError(errorText(failure)); }
  }
  useEffect(() => {
    mounted.current = true;
    void connect();
    const subscription = bridge.onDisconnect(() => { setBackend(null); applyProviderSettings(null); setError("The local backend disconnected. Reconnect to inspect running work."); });
    return () => { mounted.current = false; void subscription.then(stop => stop()); };
  }, []);

  useEffect(() => {
    if (!ready) return;
    const timer = setInterval(() => void poll(), 450);
    const freshness=setInterval(()=>setClock(Date.now()/1000),1000);
    return () => {clearInterval(timer);clearInterval(freshness);};
  }, [ready]);

  useEffect(()=>{
    if(ready && provider && providerSettings?.selected_provider===provider && providerSettings.account.expires_at!==null && clock>=providerSettings.account.expires_at && ["paid","stale"].includes(providerSettings.account.state) && !providerPending)void startProvider(false);
  },[ready,provider,providerSettings,clock,providerPending]);

  async function poll() {
    if (polling.current) return;
    polling.current = true;
    try {
      for (const previous of Object.values(state.current.operations).filter(item => active(item.status) && !item.operation_id.startsWith("saved-"))) {
        const value = await bridge.operation(previous.operation_id);
        if (!mounted.current) return;
        if(value.kind==="provider")await trackProviderOperation(value);
        else rememberOperation(value);
        if (value.kind === "conversation") {
          const conversation = Object.values(state.current.conversations).find(item => item.messages.some(message => message.operation_id === value.operation_id));
          if (conversation) mergeConversation(await bridge.conversationGet(conversation.conversation_id));
        }
        if ((value.kind === "create" || value.kind === "import") && !active(value.status)) {
          await finishProjectOperation(value);
        }
        if (["lifecycle","repository","integration"].includes(value.kind) && !active(value.status)) await finishManagementOperation(value);
        if (value.kind === "action" && !active(value.status)) {
          if (value.status === "FAILED") setError(value.error || "The original run could not be changed.");
          else if (value.result?.discarded && value.project) {
            const key = value.project.project_id + ":" + value.result.discarded;
            retiredRuns.current.add(key);
            setRunStatuses(previousStatuses => ({...previousStatuses, [key]: {...previousStatuses[key], discarded: true}}));
            for (const key of Object.keys(streams.current)) if (key.endsWith(":" + value.result.discarded)) streams.current[key].complete = true;
            const origin = Object.values(state.current.conversations).find(item => item.project?.project_id === value.project!.project_id);
            if (origin) mergeConversation(await bridge.conversationGet(origin.conversation_id));
            setNotice("Run discarded after retaining its summary.");
          } else if (value.result?.applied_count !== undefined) {
            setNotice(`Applied ${value.result.applied_count} changed paths to ${value.project?.name}.`);
            if (value.project && value.run) {
              const key = value.project.project_id + ":" + value.run.run_id;
              setRunStatuses(previous => ({...previous, [key]: {...previous[key], integrated: true}}));
            }
          }
        }
      }
      for (const conversation of Object.values(state.current.conversations)) {
        for (const message of conversation.messages) {
          if (!message.run_id) continue;
          if (conversation.project && retiredRuns.current.has(conversation.project.project_id + ":" + message.run_id)) continue;
          const key = conversation.conversation_id + ":" + message.run_id;
          const stream = streams.current[key] || {cursor: 0, text: "", complete: false};
          if (!stream.complete) {
            const chunk = await bridge.output(conversation.conversation_id, message.run_id, stream.cursor);
            const updated = {cursor: chunk.cursor, text: (stream.text + chunk.text).slice(0, 1024 * 1024), complete: chunk.complete};
            streams.current[key] = updated;
            setConversations(previous => {
              const latest = previous[conversation.conversation_id];
              if (!latest || !updated.text) return previous;
              return {...previous, [conversation.conversation_id]: {...latest, messages: latest.messages.map(current =>
                current.role === "assistant" && current.run_id === message.run_id
                  ? {...current, text: updated.text, truncated: !updated.complete && current.truncated}
                  : current)}};
            });
          }
        }
      }
      const cards = Object.values(state.current.operations).filter(item => item.project && item.run && item.kind !== "action" && item.kind !== "create");
      for (const card of cards) {
        const key = card.project!.project_id + ":" + card.run!.run_id;
        if (retiredRuns.current.has(key) || state.current.runStatuses[key]?.discarded) continue;
        if (state.current.runStatuses[key] && !active(state.current.runStatuses[key].status) && !Object.values(state.current.operations).some(item => item.kind === "action" && item.run?.run_id === card.run!.run_id && active(item.status))) continue;
        const value = await bridge.run(card.project!, card.run!.run_id);
        setRunStatuses(previous => ({...previous, [key]: value}));
      }
    } catch (failure) { if (mounted.current) setError(errorText(failure)); }
    finally { polling.current = false; }
  }

  async function pick(mode: "open" | "import") {
    if (picking || !hasProjectAccess()) return;
    const generation = modalGeneration.current;
    const requestedScope = scope.current;
    setPicking(true); setError(""); setNotice(""); setShowRecent(false);
    try {
      const path = await bridge.selectProjectDirectory();
      if (path === null || !hasProjectAccess() || generation !== modalGeneration.current || requestedScope !== scope.current) return;
      if (mode === "open") { const selected = await bridge.openProject(path); await readRecents(); await selectProject(selected); }
      else {
        setViewedRequestId(""); setImportPath(path); setImportDescription(""); setModal("import");
      }
    } catch (failure) { setError(errorText(failure)); }
    finally { setPicking(false); }
  }
  async function resume(entry: Recent) {
    if(!hasProjectAccess())return;
    let navigation = ++navigationGeneration.current;
    const requestedModal = modalGeneration.current;
    if (entry.status === "failed" || entry.import_error) {
      setShowRecent(false);setImportRecoveries(previous=>({...previous,[entry.project_id]:{project:entry,error:entry.import_error || "Import incomplete."}}));
      return;
    }
    try {
      const selected = await bridge.openProject(entry.root);
      if (!mounted.current || navigation !== navigationGeneration.current || requestedModal !== modalGeneration.current || !hasProjectAccess()) return;
      await readRecents();
      if (mounted.current && navigation === navigationGeneration.current && requestedModal === modalGeneration.current && hasProjectAccess()) {
        const selection = selectProject(selected);
        navigation = navigationGeneration.current;
        await selection;
      }
    } catch (failure) { if (mounted.current && navigation === navigationGeneration.current && requestedModal === modalGeneration.current) setError(errorText(failure)); }
  }
  function chooseSlot(slot: number) {
    if (!hasProjectAccess()) return;
    setViewedRequestId("");
    setSelectedSlot(slot); setError(""); setModal("slot"); void readTrash();
  }
  function goMain() { void selectProject(null).catch(failure => setError(errorText(failure))); }
  async function send(message: string) {
    const origin = state.current.conversations[currentConversation];
    if (!origin || !provider || !hasProjectAccess() || !providerSettings?.execution_allowed) { setError("Connect an eligible provider with available allowance in Settings first."); return; }
    setError("");
    try { const op = await bridge.send(origin.conversation_id, message, provider); rememberOperation(op); mergeConversation(await bridge.conversationGet(origin.conversation_id)); }
    catch (failure) { setError(errorText(failure)); }
  }
  async function createProject() {
    if(!hasProjectAccess() || submitting || creationId || busyProjectForm())return;
    const request = beginRequest({kind:"create",name,description,repository,mode:repositoryMode,slot:selectedSlot});
    const {origin,draft} = request;
    if (draft.kind !== "create") return;
    setSubmitting(true); setError("");
    try { await trackProjectOperation(await bridge.createProject(draft.name,draft.description,undefined,draft.mode === "no_repo" ? undefined : draft.repository || undefined,draft.slot,draft.mode || undefined),origin); }
    catch (failure) { changeRequest(request.id,{status:"failed",error:errorText(failure)});if (ownsProjectOrigin(origin)) setError(errorText(failure)); }
    finally { if (ownsProjectOrigin(origin)) setSubmitting(false); }
  }
  async function selectRepository() {
    const origin=projectOperationOrigin();
    setPicking(true); setError("");
    try { const path = await bridge.selectProjectDirectory(); if (path !== null && ownsProjectOrigin(origin)) setRepository(path); }
    catch (failure) { if(ownsProjectOrigin(origin))setError(errorText(failure)); }
    finally { setPicking(false); }
  }
  async function importProject() {
    if(!hasProjectAccess() || submitting || creationId || importStart!=="idle" || busyProjectForm())return;
    const draft = {kind:"new" as const,path:importPath,description:importDescription,mode:repositoryMode,slot:selectedSlot};
    const request = beginRequest(draft);
    const {origin} = request;
    setSubmitting(true); setError("");
    let startAccepted = false;
    try {
      const value = await bridge.importProject(draft.path,draft.description,provider || undefined,draft.slot,draft.mode || undefined);
      startAccepted = true;
      if (value.operation) await trackProjectOperation(value.operation, origin);
      else if (value.project) {
        forgetRequest(request.id);
        const ownsOrigin = ownsProjectOrigin(origin);
        if (ownsOrigin) setModal(null);
        const generation = modalGeneration.current;
        setNotice("Project ready."); await readRecents();
        if (ownsOrigin && !origin.background && scope.current === origin.scope && generation === modalGeneration.current) await selectProject(value.project);
      }
    } catch (failure) {
      if (!startAccepted) {
        changeRequest(request.id,{status:"failed",error:errorText(failure)});
      } else if (ownsProjectOrigin(origin)) setError(errorText(failure));
      else setNotice(errorText(failure));
    }
    finally { if (ownsProjectOrigin(origin)) setSubmitting(false); }
  }
  async function recoverImport(action: "retry" | "discard", retained?:ProjectRef) {
    if (!retained || busyImport(retained.project_id) || action === "retry" && !hasProjectAccess()) return;
    const origin = retained;
    const request = action === "retry" ? beginRequest({kind:"retry",project:retained}) : null;
    const operationOrigin = request?.origin || projectOperationOrigin();
    operationOrigin.background = operationOrigin.modal !== "import";
    if (operationOrigin.modal === "import") setSubmitting(true);
    setError("");
    let startAccepted = false;
    try {
      if (action === "retry") {
        const value = await bridge.retryImport(origin, provider || undefined);
        startAccepted = true;
        if (value.operation) await trackProjectOperation(value.operation, operationOrigin);
        else if (value.project) {
          if(request)forgetRequest(request.id);clearImportRecovery(origin.project_id); setNotice("Project ready.");
          const ownsOrigin = ownsProjectOrigin(operationOrigin);
          if (ownsOrigin && operationOrigin.modal === "import") setModal(null);
          const generation = modalGeneration.current;
          await readRecents();
          if (ownsOrigin && !operationOrigin.background && scope.current === operationOrigin.scope && generation === modalGeneration.current) await selectProject(value.project);
        }
      } else {
        const value = await bridge.discardImport(origin);
        if (value.operation) await trackProjectOperation(value.operation, operationOrigin);
        else { clearImportRecovery(origin.project_id); setNotice(value.message || "Incomplete import discarded; repository and authored content preserved."); await readRecents(); }
      }
    } catch (failure) {
      if (action === "retry" && !startAccepted) {
        if(request)changeRequest(request.id,{status:"failed",error:errorText(failure)});
      } else if (ownsProjectOrigin(operationOrigin)) setError(errorText(failure));
      else setNotice(errorText(failure));
    }
    finally { if (ownsProjectOrigin(operationOrigin)) setSubmitting(false); }
  }
  async function closeModal() {
    if (modal === "import") {
      if (viewedRequest) viewedRequest.origin.background = true;
      setModal(null); setError(""); return;
    }
    if (modal === "restore" && viewedRequest?.draft.kind === "lifecycle") viewedRequest.origin.background = true;
    if (modal === "create" && viewedRequest && ["starting","cancelling"].includes(viewedRequest.status)) { viewedRequest.origin.cancelRequested=true;viewedRequest.origin.background=true;changeRequest(viewedRequest.id,{status:"cancelling"}); }
    const origin = viewedRequest?.origin;
    if (creationId && active(operations[creationId]?.status) && origin?.modal && ownsProjectOrigin(origin) && origin.modal === modal) {
      try {
        const result = await bridge.cancelOperation(creationId);
        rememberOperation(result);
        if (!active(result.status)) {
          await finishProjectOperation(result);
        }
      } catch (failure) { setError(errorText(failure)); }
      return;
    }
    setModal(null); setError("");
  }
  async function startRestore(draft:RestoreDraft) {
    const request=beginRequest({kind:"lifecycle",...draft});
    try {
      const value=await bridge.lifecycle(draft.project,draft.action,draft.options);
      changeRequest(request.id,{status:"accepted",operationId:value.operation_id});
      if(request.origin.cancelRequested && active(value.status)) {
        try {return await bridge.cancelOperation(value.operation_id);}
        catch(failure){changeRequest(request.id,{error:errorText(failure)});}
      }
      return value;
    } catch(failure) {changeRequest(request.id,{status:"failed",error:errorText(failure)});throw failure;}
  }
  function reopenRestore(request:ProjectRequest) {
    if(request.draft.kind!=="lifecycle")return;
    setError("");setModal("restore");setViewedRequestId(request.id);setSelectedSlot(request.draft.slot);
    request.origin.scope=scope.current;request.origin.modal="restore";request.origin.generation=modalGeneration.current;
  }
  function reopenCreate(request:ProjectRequest) {
    if(request.draft.kind!=="create")return;
    const draft=request.draft;
    setError("");setModal("create");setViewedRequestId(request.id);setName(draft.name);setDescription(draft.description);setRepository(draft.repository);setRepositoryMode(draft.mode);setSelectedSlot(draft.slot);
    request.origin.scope=scope.current;request.origin.modal="create";request.origin.generation=modalGeneration.current;
  }
  async function openSummary(kind: "ideas" | "tasks") {
    if (!project || !hasProjectAccess()) return;
    const origin = project;
    setModal(kind); setSummary(null); setSummaryProject(origin.name); setSummaryOrigin({project:origin,kind}); setLoadingMore(false); setError("");
    const generation = modalGeneration.current;
    try { const result = await bridge.summary(origin, kind); if (generation === modalGeneration.current) setSummary(result); }
    catch (failure) { if (generation === modalGeneration.current) setError(errorText(failure)); }
  }
  async function saveIdea() {
    if (!summaryOrigin || summaryOrigin.kind !== "ideas" || !ideaTitle.trim() || ideaRequest.current || !hasProjectAccess()) return;
    const origin = summaryOrigin.project;
    const generation = modalGeneration.current;
    ideaRequest.current = true; setSavingIdea(true); setError("");
    let saved = false;
    try {
      await bridge.addIdea(origin, ideaTitle.trim(), ideaDescription);
      saved = true;
      if (!mounted.current || generation !== modalGeneration.current) return;
      setEditingIdea(false); setIdeaTitle(""); setIdeaDescription("");
      const result = await bridge.summary(origin, "ideas");
      if (mounted.current && generation === modalGeneration.current) setSummary(result);
    } catch (failure) {
      if (mounted.current && generation === modalGeneration.current) setError(saved ? `Idea saved, but the list could not be refreshed: ${errorText(failure)}` : errorText(failure));
    } finally { ideaRequest.current = false; if (mounted.current) setSavingIdea(false); }
  }
  async function openExecution() {
    if (!project || !hasProjectAccess()) return;
    const origin = project;
    setExecutionProject(origin); setSelectedGroups([]); setSummary(null); setSummaryProject(origin.name); setSummaryOrigin({project:origin,kind:"tasks"}); setLoadingMore(false); setModal("execute"); setError("");
    const generation = modalGeneration.current;
    try { const result = await bridge.summary(origin, "tasks"); if (generation === modalGeneration.current) setSummary(result); }
    catch (failure) { if (generation === modalGeneration.current) setError(errorText(failure)); }
  }
  async function loadMore() {
    const cursor = summary?.next_cursor;
    if (!summaryOrigin || cursor === null || cursor === undefined || loadingMore) return;
    const generation = modalGeneration.current;
    const origin = summaryOrigin;
    setLoadingMore(true); setError("");
    try {
      const page = await bridge.summary(origin.project, origin.kind, cursor);
      if (generation !== modalGeneration.current) return;
      setSummary(previous => {
        if (!previous) return page;
        const groups = [...(previous.groups || [])];
        const groupIds = new Set(groups.map(group => group.id));
        for (const group of page.groups || []) if (!groupIds.has(group.id)) {groups.push(group); groupIds.add(group.id);}
        return {...page,items:[...previous.items,...page.items],groups,empty:previous.empty && page.empty};
      });
    } catch (failure) {if (generation === modalGeneration.current) setError(errorText(failure));}
    finally {if (generation === modalGeneration.current) setLoadingMore(false);}
  }
  async function executeTasks() {
    if (!executionProject || selectedGroups.length === 0 || !provider || !hasProjectAccess() || !providerSettings?.execution_allowed) return;
    const origin = executionProject;
    const generation = modalGeneration.current;
    setSubmitting(true); setError("");
    try {
      const result = await bridge.execute(origin, provider, selectedGroups);
      if (result.operation) rememberOperation(result.operation);
      if (generation !== modalGeneration.current) return;
      if (result.empty) {setSummary({kind:"tasks",empty:true,items:[],groups:[]}); setSelectedGroups([]);}
      else if (result.operation) {setModal(null); setNotice(`Started selected groups for ${origin.name}.`);}
    } catch (failure) { if (generation === modalGeneration.current) setError(errorText(failure)); }
    finally { if (generation === modalGeneration.current) setSubmitting(false); }
  }
  async function actOnRun(target: RunTarget, action: "apply" | "discard" | "cancel", summary = "") {
    setError("");
    try { rememberOperation(await bridge.runAction(target.project, target.run_id, action, summary)); if (action === "discard") setModal(null); }
    catch (failure) { setError(errorText(failure)); }
  }
  const conversation = conversations[currentConversation];
  const busy = Boolean(conversation?.messages.some(message => active(message.status)));
  const currentOperation = conversation?.messages.filter(message => active(message.status)).at(-1)?.operation_id;
  const viewedImport = operations[importViewId || creationId]?.kind === "import" ? operations[importViewId || creationId] : undefined;
  const importPending = importStart !== "idle";
  const reservedSlots = Array.from(new Set([...serverReservedSlots,...Object.values(projectRequests).flatMap(request=>{
    if(!requestBusy(request))return [];
    const slot=request.draft.kind==="new" || request.draft.kind==="create" ? request.draft.slot : request.draft.kind==="lifecycle" && request.draft.action==="restore" ? request.draft.options?.atlas_slot : undefined;
    return slot === undefined ? [] : [slot];
  })]));
  const restoreRequest = viewedRequest?.draft.kind === "lifecycle" ? {draft:viewedRequest.draft,operationId:viewedRequest.operationId,pending:["starting","cancelling"].includes(viewedRequest.status),error:viewedRequest.error,reopened:viewedRequest.origin.background} : undefined;
  const moreEntries = summary?.next_cursor !== null && summary?.next_cursor !== undefined
    ? <button type="button" disabled={loadingMore} onClick={() => void loadMore()}>{loadingMore ? "Loading…" : "Load more"}</button> : null;
  const cards = Object.values(operations).filter(item => item.project && ["conversation", "execute"].includes(item.kind) && (item.project.project_id === project?.project_id || active(item.run ? runStatuses[item.project.project_id + ":" + item.run.run_id]?.status || item.status : item.status))).filter((item,index,all) => !item.run || all.findIndex(other => other.project?.project_id === item.project?.project_id && other.run?.run_id === item.run?.run_id) === index);
  const accessReason=providerPending?"Verifying the provider account?":provider && provider!==providerSettings?.selected_provider?"Connect the selected provider in Settings.":providerSettings?.account.expires_at!==null && providerSettings?.account.expires_at!==undefined && clock>=providerSettings.account.expires_at?"Provider subscription verification expired. Refreshing?":providerSettings?.account.reason || "Connect a paid provider account in Settings to use projects.";
  const toolbar = <span className="provider-toolbar">{provider ? provider.charAt(0).toUpperCase()+provider.slice(1) : "No provider selected"}</span>;
  const actions = <div className="run-cards">{cards.map(card => {
    if (!card.run) return <section className="run-card" key={card.operation_id} aria-label={`Operation for ${card.project!.name}`}><strong>{card.kind === "execute" ? "Task operation" : "Conversation operation"} · {card.project!.name}</strong>
      <p role="status">{card.status} · {card.phase}</p>{card.error && <p role="alert">{card.error}</p>}
      {active(card.status) && <button onClick={() => void bridge.cancelOperation(card.operation_id).then(rememberOperation).catch(failure => setError(errorText(failure)))}>Cancel operation</button>}</section>;
    const target = {project: card.project!, run_id: card.run!.run_id};
    const key = target.project.project_id + ":" + target.run_id;
    const run = runStatuses[key];
    const engineRun = Boolean(card.run?.engine || run?.engine);
    if (run?.discarded) return null;
    const actionPending = Object.values(operations).some(item => item.kind === "action" && item.run?.run_id === target.run_id && active(item.status));
    return <section className="run-card" key={card.operation_id} aria-label={`Run for ${target.project.name}`}><strong>{card.kind === "execute" ? "Task run" : "Conversation run"} · {target.project.name}</strong>
      <p role="status">{run?.integrated ? "Changes applied" : (run?.status || card.status) + " · changes remain isolated"}</p>
      {run?.archived && <p>Archived after source update. Its original outcome is retained.</p>}
      {engineRun && card.message && <p>{card.message}</p>}
      {card.error && <p role="alert">{card.error}</p>}
      <div className="button-row">{active(run?.status || card.status) ? <button disabled={actionPending} onClick={() => void actOnRun(target, "cancel")}>Cancel run</button> : engineRun ? <p>Task history retained.</p> : <>
        {run?.status === "SUCCEEDED" && !run.integrated && !run.archived && <button disabled={actionPending || !projectAccess} onClick={() => void actOnRun(target, "apply")}>Apply Changes</button>}
        <button disabled={actionPending} onClick={() => {setDiscardTarget(target); setDiscardSummary("Reviewed this run and retained its outcome."); setModal("discard");}}>Discard</button>
      </>}</div></section>;
  })}</div>;

  return <><div ref={atlasShell} className="app-shell" inert={modal !== null} data-gui-ready={ready ? "true" : "false"} data-page={showDefinitions ? "definitions" : project ? "project" : "main"}>
    <header className="atlas-header"><button className="brand atlas-surface" aria-label="Main page" onClick={goMain}><img src={reference} alt="Corinthos" /></button></header>
    <main>{showDefinitions ? <Definitions darkMode={darkMode} onDarkMode={setDarkMode} settings={providerSettings} provider={provider} ready={ready} operation={providerOperation} saving={modelSaving || providerRequesting} error={error} onSelect={chooseProvider} onConnect={()=>void startProvider(true)} onRefresh={()=>void startProvider(false)} onDisconnect={()=>void disconnectProvider()} onSelectPath={()=>void pickProvider()} onCancel={()=>{if(providerOperation)void cancelProviderOperation(providerOperation.operation_id);}} onModel={(tier,model)=>void setModel(tier,model)} onBack={()=>void backFromDefinitions().catch(failure=>setError(errorText(failure)))}/> : <>
      <div className="atlas-scene"><AtlasCanvas projects={recent} reservedSlots={reservedSlots} selectedProjectId={project?.project_id || null} disabled={!projectAccess} onSelectMain={goMain} onSelectProject={selected => void resume(selected)} onSelectSlot={chooseSlot}/></div>
      <section className="atlas-project-panel atlas-surface" aria-label={project ? "Project navigation" : "Atlas navigation"}>
        {project ? <><div className="project-panel-heading"><span className="eyebrow">SELECTED PROJECT</span><button type="button" aria-label="Deselect project" onClick={goMain}>×</button></div><h2 title={project.name} aria-label={project.name}>{panelTitle(project.name)}</h2><div className="project-actions"><button disabled={!projectAccess} onClick={() => void openSummary("ideas")}>Idea List</button><button disabled={!projectAccess} onClick={() => void openSummary("tasks")}>Task List</button><button className="primary" onClick={() => void openExecution()} disabled={!projectAccess}>Execute Task</button><button className="delete-project-action" disabled={!projectAccess || !project.managed} onClick={() => openManagement("delete")}>Delete Project</button><button disabled={!projectAccess || !project.managed} onClick={() => openManagement("repository")}>Repository</button></div></> : <><span className="eyebrow">YOUR WORKSPACE</span><p className="atlas-project-count" aria-label={`${recent.filter(entry=>entry.atlas_slot!==null).length} of ${ATLAS_CAPACITY} project slots occupied`}>{recent.filter(entry=>entry.atlas_slot!==null).length}<span> / {ATLAS_CAPACITY}</span></p></>}
      </section>
      <div className="atlas-status">
        {recent.some(entry=>entry.atlas_slot===null) && <p className="notice">Existing projects outside the Atlas remain in the project list.<button type="button" onClick={()=>setShowRecent(value=>!value)} disabled={!projectAccess}>Existing projects</button></p>}
        {showRecent && <div className="recents" role="group" aria-label="All projects">{recent.map((entry, index) => <button key={entry.root + index} disabled={!entry.available || !projectAccess} onClick={() => void resume(entry)} title={entry.root}><strong>{entry.name}</strong><small>{!entry.available ? "Unavailable — choose another folder" : entry.import_error || entry.status === "failed" ? "Import incomplete" : entry.atlas_slot===null ? "Outside Atlas capacity" : entry.root}</small></button>)}<button className="choose-other" disabled={!projectAccess || picking} onClick={() => void pick("open")}>... <span>Choose Other</span></button></div>}

{!ready && <div className="connection-state" role="status">{error || "Connecting to the local backend…"}<button onClick={() => void connect(true)}>Reconnect</button></div>}
      {picking && <p className="notice" role="status">Choose a local project folder. Cancel leaves the project unchanged.</p>}
      {notice && <p className="notice" role="status">{notice}<button aria-label="Dismiss notice" onClick={() => setNotice("")}>×</button></p>}
      {error && ready && <p className="error-banner" role="alert">{error}<button aria-label="Dismiss error" onClick={() => setError("")}>×</button></p>}
      {Object.values(projectRequests).filter(request=>request.draft.kind==="new" || request.draft.kind==="retry").map(request=>{
        const draft=request.draft,op=request.operationId ? operations[request.operationId] : undefined;
        if(draft.kind!=="new" && draft.kind!=="retry")return null;
        if(request.status==="failed")return <section className="notice" key={request.id} aria-label="Failed import start"><strong>Import request failed</strong><p>{draft.kind==="new"?draft.path:draft.project.name}</p><p>{request.error}</p><div className="button-row"><button onClick={()=>reopenImport(request)}>View import</button><button onClick={()=>forgetRequest(request.id)}>Dismiss import status</button></div></section>;
        if(!request.origin.background)return null;
        const pending=["starting","cancelling"].includes(request.status);
        return <section className="notice" key={request.id} aria-label="Background import"><strong>{op?.project?.name || (draft.kind==="new"?draft.path:draft.project.name)}</strong><ImportProgress operation={op} starting={pending} cancelling={request.status==="cancelling"}/>{op?.error && <p>{op.error}</p>}<div className="button-row"><button onClick={()=>reopenImport(request)}>View import</button>{pending || active(op?.status)?<button disabled={request.status==="cancelling" || op?.cancel_requested} onClick={()=>void cancelImport(op,request)}>Cancel import</button>:<>{op?.status==="SUCCEEDED" && op.project && <button disabled={!projectAccess} onClick={()=>void selectProject(op.project)}>Open project</button>}<button onClick={()=>forgetRequest(request.id)}>Dismiss import status</button></>}</div></section>;
      })}
      {Object.values(importRecoveries).map(recovery=><section className="notice" key={recovery.project.project_id} aria-label="Incomplete project import"><strong>Import incomplete · {recovery.project.name}</strong><p>{recovery.error}</p><div className="button-row"><button disabled={busyImport(recovery.project.project_id) || !projectAccess} onClick={()=>void recoverImport("retry",recovery.project)}>Retry import</button>{recovery.project.status!=="ready" && <button disabled={busyImport(recovery.project.project_id)} onClick={()=>void recoverImport("discard",recovery.project)}>Discard incomplete import</button>}</div></section>)}
      {Object.values(projectRequests).filter(request=>request.draft.kind==="create" && (request.origin.background || request.status==="failed")).map(request=><section className="notice" key={request.id} aria-label="Project creation status"><strong>{request.draft.kind==="create" && request.draft.name || "Project creation"}</strong><p role="status">{request.error || (request.status==="cancelling" ? "Cancellation pending" : request.operationId && operations[request.operationId]?.phase) || "Preparing project"}</p><button onClick={()=>reopenCreate(request)}>View project request</button>{!requestBusy(request) && <button onClick={()=>forgetRequest(request.id)}>Dismiss project status</button>}</section>)}
      {Object.values(projectRequests).filter(request=>request.draft.kind==="lifecycle" && (request.origin.background || request.status==="failed")).map(request=>{const op=request.operationId?operations[request.operationId]:undefined;const pending=["starting","cancelling"].includes(request.status);return <section key={request.id} className="notice" aria-label="Retained restore operation"><strong>{request.draft.kind==="lifecycle" && request.draft.project.name}</strong><p role="status">{request.error || op?.error || op?.phase || (request.status==="cancelling"?"Cancellation pending":"Starting project operation...")}</p><button onClick={()=>reopenRestore(request)}>View project operation</button>{pending?<button disabled={request.status==="cancelling"} onClick={()=>{request.origin.cancelRequested=true;changeRequest(request.id,{status:"cancelling"});}}>Cancel operation</button>:op && active(op.status) && <button disabled={op.cancel_requested} onClick={()=>void bridge.cancelOperation(op.operation_id).then(rememberManagementOperation).catch(failure=>changeRequest(request.id,{error:errorText(failure)}))}>Cancel operation</button>}{!requestBusy(request) && <button onClick={()=>forgetRequest(request.id)}>Dismiss project status</button>}</section>;})}
      {!projectAccess && ready && <section className="notice" role="status">{accessReason}<button onClick={openDefinitions}>Open Settings</button></section>}
      {Object.values(operations).filter(op=>op.kind==="provider" && active(op.status)).map(op=><section className="notice" key={op.operation_id} role="status"><span>{op.phase}</span><button onClick={()=>void cancelProviderOperation(op.operation_id)}>Cancel connection</button></section>)}
      {Object.values(operations).filter(op=>["lifecycle","repository","integration"].includes(op.kind) && active(op.status) && !Object.values(projectRequests).some(request=>request.draft.kind==="lifecycle" && request.operationId===op.operation_id)).map(op=><section className="notice" key={op.operation_id} role="status" aria-label="Project operation"><strong>{op.project?.name || "Project operation"}</strong><span>{op.phase}</span>{op.result?.login_url && <a href={op.result.login_url} target="_blank" rel="noreferrer">Complete GitHub sign-in{op.result.user_code ? `: ${op.result.user_code}` : ""}</a>}<button disabled={op.cancel_requested} onClick={()=>void bridge.cancelOperation(op.operation_id).then(rememberManagementOperation).catch(failure=>setError(errorText(failure)))}>{op.cancel_requested ? "Cancellation pending" : "Cancel operation"}</button></section>)}
      {project && !projectAccess && <section className="project-lock"><p>Project access is locked until the provider account is verified.</p></section>}
      </div>
      <div className="atlas-chat-dock">{project && !projectAccess ? actions : <ConversationView compact key={currentConversation || scope.current} title={project ? project.name : "Main Chat"} messages={conversation?.messages || []} busy={busy || !ready || !conversation || !executionAllowed} error={conversation?.omitted ? "Older messages were omitted from this bounded view." : undefined} onSend={message => void send(message)} onCancel={currentOperation ? () => void bridge.cancelOperation(currentOperation).then(rememberOperation).catch(failure => setError(errorText(failure))) : undefined} toolbar={toolbar} actions={actions}/>}</div>
    </>}
    </main>
    {!showDefinitions && <footer className="atlas-footer"><button className="update-button atlas-surface" onClick={() => {setError(""); setModal("update");}}>Update</button><button className="definitions-icon" aria-label="Settings" title="Settings" onClick={openDefinitions} disabled={!ready}><img src={settingsIcon} alt="" aria-hidden="true" /><span className="visually-hidden">Settings</span></button><small>{backend?.desktop.version || "Corinthos"} · {ready ? "Local" : "Connecting"}</small></footer>}
  </div>
  {modal && <Modal title={modal === "slot" ? "Add a project" : modal === "create" ? "Create Project" : modal === "import" ? "Import Project" : modal === "execute" ? `Execute Task — ${summaryProject}` : modal === "update" ? "Update Corinthos" : modal === "discard" ? "Discard isolated run" : modal === "restore" ? "Restore Project" : modal === "delete" ? `Delete Project ? ${managementProject?.name || "Project"}` : modal === "repository" ? `Repository ? ${managementProject?.name || "Project"}` : `${modal === "ideas" ? "Idea List" : "Task List"} — ${summaryProject}`} onClose={() => void closeModal()}>
    {error && <p role="alert">{error}</p>}
    {modal === "slot" && <><p className="slot-introduction">Create, import or restore a project into this space.</p><div className="slot-options"><button type="button" aria-label="Create Project" onClick={()=>setModal("create")} disabled={!projectAccess}>Create Project<span>A new project with its own context</span></button><button type="button" aria-label="Import Project" onClick={()=>void pick("import")} disabled={!projectAccess || picking}>Import Project<span>Connect an existing repository</span></button><button type="button" aria-label="Restore Project" onClick={()=>setModal("restore")} disabled={!projectAccess || trashStatus.loading || Boolean(trashStatus.error) || trashStatus.total===0}>Restore Project<span>Bring a retained project back from Trash</span></button></div>{trashStatus.loading && <p role="status">Checking Corinthos Trash...</p>}{trashStatus.error && <><p role="alert">{trashStatus.error}</p><button type="button" onClick={()=>void readTrash()}>Retry Trash status</button></>}</>}
    {modal === "create" && <form onSubmit={event => {event.preventDefault(); void createProject();}}>
      <label htmlFor="project-name">Project name</label><input id="project-name" value={name} maxLength={80} required disabled={creationBusy} onChange={event => setName(event.target.value)} />
      <label htmlFor="project-description">Project description</label><textarea id="project-description" value={description} maxLength={4000} disabled={creationBusy} onChange={event => setDescription(event.target.value)} />
      <p className="destination">Project data: <span>{base}</span></p>
      <label htmlFor="create-repository-mode">Repository mode</label><select id="create-repository-mode" value={repositoryMode || (repository ? "repo_collaborator" : "no_repo")} disabled={creationBusy} onChange={event=>setRepositoryMode(event.target.value as RepositoryMode)}>{(Object.keys(modeLabels) as RepositoryMode[]).map(mode=><option key={mode} value={mode}>{modeLabels[mode]}</option>)}</select>
      {(repositoryMode || (repository ? "repo_collaborator" : "no_repo"))==="no_repo" ? <p>Corinthos keeps the project's real local Git source in Repo Simulation. No GitHub connection is required.</p> : <p>GitHub identity and permissions are verified separately before publishing.</p>}
      <p className="destination">Repository: <span>{repositoryMode==="no_repo" ? "Managed Repo Simulation" : repository || "Managed Repo Simulation, or select an external repository"}</span></p><button type="button" disabled={picking || creationBusy || !projectAccess || repositoryMode==="no_repo"} onClick={() => void selectRepository()}>Select repository</button>
      {creationId && <p role="status">{operations[creationId]?.phase || "Preparing"}{operations[creationId]?.cancel_requested ? " · cancellation pending" : ""}</p>}
      <div className="button-row"><button type="button" onClick={() => void closeModal()}>Cancel</button><button className="primary" disabled={submitting || creationBusy || !projectAccess || Boolean(repositoryMode && repositoryMode!=="no_repo" && !repository)} type="submit">Create Project</button></div>
    </form>}
    {modal === "import" && <form onSubmit={event => {event.preventDefault(); if(viewingFailedStart && failedImportStart?.kind === "retry")void recoverImport("retry",failedImportStart.project);else void importProject();}}>
      {viewingFailedStart && failedImportStart?.kind === "retry" ? <><p className="destination">{failedImportStart.project.name} · <span>{failedImportStart.project.root}</span></p><p role="alert">{failedImportStart.error}</p><div className="button-row"><button type="button" onClick={()=>void closeModal()}>Close</button><button type="submit" disabled={submitting || !projectAccess}>Retry import</button></div></> : viewedImport || importPending ? <>
        <p className="destination">{viewedImport?.project?.name || "Project import"}{viewedImport?.project?.root && <span> · {viewedImport.project.root}</span>}</p>
        {viewedImport?.error && <p role="alert">{viewedImport.error}</p>}
        <ImportProgress operation={viewedImport} starting={importPending && !viewedImport} cancelling={importStart === "cancelling"}/>
        <div className="button-row">{active(viewedImport?.status) || importPending ? <><button type="button" disabled={importStart === "cancelling" || viewedImport?.cancel_requested} onClick={()=>void cancelImport(viewedImport)}>Cancel import</button><button type="button" onClick={()=>void closeModal()}>Continue in background</button></> : <><button type="button" onClick={()=>void closeModal()}>Close</button>{viewedImport?.status === "SUCCEEDED" && viewedImport.project ? <button type="button" disabled={!projectAccess} onClick={()=>{setModal(null);void selectProject(viewedImport.project);}}>Open project</button> : viewedImport?.project && <button type="button" disabled={creationBusy || !projectAccess} onClick={()=>void recoverImport("retry",viewedImport.project || undefined)}>Retry import</button>}</>}</div>
      </> : <>
        {viewingFailedStart && failedImportStart && <p role="alert">{failedImportStart.error}</p>}
        <p className="destination">Repository: <span>{importPath}</span></p><label htmlFor="import-repository-mode">Repository mode</label><select id="import-repository-mode" value={repositoryMode || "repo_collaborator"} disabled={creationBusy} onChange={event=>setRepositoryMode(event.target.value as RepositoryMode)}>{(Object.keys(modeLabels) as RepositoryMode[]).map(mode=><option key={mode} value={mode}>{modeLabels[mode]}</option>)}</select><p>{repositoryMode==="no_repo" ? "Corinthos copies ordinary source into its managed Repo Simulation. The original folder is preserved." : "The repository stays in this folder. Corinthos stores project context and workflow history separately."}</p><label htmlFor="import-description">Project description</label><textarea id="import-description" value={importDescription} maxLength={4000} disabled={creationBusy} onChange={event => setImportDescription(event.target.value)} /><div className="button-row"><button type="button" onClick={() => void closeModal()}>Cancel</button><button className="primary" disabled={submitting || creationBusy || !projectAccess}>{viewingFailedStart && failedImportStart ? "Retry import" : "Import selected project"}</button></div>
      </>}
    </form>}

    {["delete","restore","repository"].includes(modal) && !projectAccess && <p role="alert">{accessReason}</p>}
    {modal === "delete" && projectAccess && managementProject && <DeleteProject project={managementProject} operations={operations} onOperation={rememberManagementOperation} onClose={()=>setModal(null)}/>}
    {modal === "repository" && projectAccess && managementProject && <RepositoryProject project={managementProject} operations={operations} onOperation={rememberManagementOperation}/>}
    {modal === "restore" && projectAccess && <RestoreProject key={viewedRequest?.draft.kind==="lifecycle"?viewedRequest.id:"new-restore"} slot={selectedSlot} initialRequest={restoreRequest} onRequest={startRestore} operations={operations} onOperation={rememberManagementOperation} onRestored={async restored=>{if(hasProjectAccess() && viewedRequest && ownsProjectOrigin(viewedRequest.origin) && !viewedRequest.origin.background)await selectProject(restored);}} onClose={()=>setModal(null)}/>}
    {modal === "update" && <ProductUpdate methods={backend?.connection === "ready" ? backend.handshake.methods : []} />}
    {(modal === "ideas" || modal === "tasks") && <>{editingIdea ? <form aria-label="Add a new idea" onSubmit={event => {event.preventDefault(); void saveIdea();}}><label htmlFor="idea-title">Title</label><input id="idea-title" value={ideaTitle} required maxLength={160} autoFocus disabled={savingIdea} onChange={event => setIdeaTitle(event.target.value)} /><label htmlFor="idea-description">Description</label><textarea id="idea-description" value={ideaDescription} maxLength={16000} disabled={savingIdea} onChange={event => setIdeaDescription(event.target.value)} /><div className="button-row"><button type="button" disabled={savingIdea} onClick={() => {setEditingIdea(false); setError("");}}>Cancel</button><button className="primary" disabled={savingIdea || !ideaTitle.trim() || !projectAccess}>{savingIdea ? "Saving…" : "Save Idea"}</button></div></form> : <>{!summary && !error ? <p role="status">Reading current project content…</p> : summary?.empty ? <p className="empty">Nothing Yet</p> : <ul className="summary-list">{summary?.items.map((item,index) => <li key={index}>{item}</li>)}</ul>}{moreEntries}{modal === "ideas" && <div className="button-row"><button type="button" disabled={!summary || loadingMore || savingIdea || !projectAccess} onClick={() => {setEditingIdea(true); setError("");}}>Add New Idea</button></div>}</>}</>}
    {modal === "execute" && <>{!summary && !error ? <p role="status">Reading implementation groups…</p> : summary && !summary.groups?.length && !moreEntries ? <p className="empty">Nothing Yet</p> : summary?.groups?.length ? <><p>Choose the groups to execute for {executionProject?.name}.</p><ul className="summary-list">{summary.groups.map(group => <li key={group.id}><label style={{display:"flex",alignItems:"center",gap:"0.7rem"}}><input style={{width:"auto"}} type="checkbox" checked={selectedGroups.includes(group.id)} onChange={event => setSelectedGroups(previous => event.target.checked ? [...previous, group.id] : previous.filter(id => id !== group.id))} />{group.title} · {group.status}</label></li>)}</ul>{!executionAllowed && <p>Provider allowance is exhausted or unavailable. Check Settings before executing groups.</p>}<div className="button-row"><button type="button" onClick={() => void closeModal()}>Cancel</button><button className="primary" disabled={submitting || selectedGroups.length === 0 || !provider || !executionAllowed} onClick={() => void executeTasks()}>Execute selected groups</button></div></> : summary && <p>No executable groups on this page.</p>}{moreEntries}</>}
    {modal === "discard" && discardTarget && <form onSubmit={event => {event.preventDefault(); void actOnRun(discardTarget, "discard", discardSummary);}}><p>Discard the isolated output for <strong>{discardTarget.project.name}</strong>. Existing project files are preserved.</p><label htmlFor="discard-summary">Retained outcome summary</label><textarea id="discard-summary" value={discardSummary} required maxLength={2048} onChange={event => setDiscardSummary(event.target.value)} /><div className="button-row"><button type="button" onClick={() => void closeModal()}>Cancel</button><button className="primary">Discard</button></div></form>}
  </Modal>}
  </>;
}
