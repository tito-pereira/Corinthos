// SPDX-License-Identifier: MPL-2.0
import { useEffect, useRef, useState, type ReactNode } from "react";
import { bridge, type BackendSnapshot, type Conversation, type GuiOperation, type ProjectRef, type ProjectSummary, type ProviderStatus, type RunStatus } from "./bridge";
import { ConversationView } from "./ConversationView";
import { ProductUpdate } from "./ProductUpdate";
import reference from "./assets/branding/corinthos-reference.png";

const active = (status?: string) => status === "STARTING" || status === "RUNNING";
const errorText = (error: unknown) => error instanceof Error ? error.message : String(error);
type ModalState = null | "create" | "import" | "execute" | "provider" | "update" | "ideas" | "tasks" | "discard";
type Recent = ProjectRef & { available: boolean };
type RunTarget = { project: ProjectRef; run_id: string };
type ProjectOperationOrigin = {scope: string; modal: ModalState; generation: number};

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
  const [backend, setBackend] = useState<BackendSnapshot | null>(null);
  const [project, setProject] = useState<ProjectRef | null>(null);
  const [providers, setProviders] = useState<ProviderStatus[]>([]);
  const [provider, setProvider] = useState("");
  const [recent, setRecent] = useState<Recent[]>([]);
  const [base, setBase] = useState("");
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
  const [importRecovery, setImportRecovery] = useState<{project: ProjectRef; error: string} | null>(null);
  const [creationId, setCreationId] = useState("");
  const [providerName, setProviderName] = useState("local");
  const [command, setCommand] = useState("");
  const [providerReturn, setProviderReturn] = useState<ModalState>(null);
  const [summary, setSummary] = useState<ProjectSummary | null>(null);
  const [summaryProject, setSummaryProject] = useState("");
  const [summaryOrigin, setSummaryOrigin] = useState<{project: ProjectRef; kind: "ideas" | "tasks"} | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [executionProject, setExecutionProject] = useState<ProjectRef | null>(null);
  const [selectedGroups, setSelectedGroups] = useState<string[]>([]);
  const [discardTarget, setDiscardTarget] = useState<RunTarget | null>(null);
  const [discardSummary, setDiscardSummary] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const state = useRef({ conversations, operations, runStatuses, project, creationId, modal });
  state.current = { conversations, operations, runStatuses, project, creationId, modal };
  const scope = useRef("main");
  const modalGeneration = useRef(0);
  const polling = useRef(false);
  const mounted = useRef(true);
  const streams = useRef<Record<string, { cursor: number; text: string; complete: boolean }>>({});
  const retiredRuns = useRef(new Set<string>());
  const projectOperationOrigins = useRef<Record<string, ProjectOperationOrigin>>({});
  const ready = backend?.connection === "ready";

  function setModal(value: ModalState) {
    modalGeneration.current++;
    setSubmitting(false);
    setModalState(value);
  }
  function projectOperationOrigin(): ProjectOperationOrigin {
    return {scope:scope.current,modal:state.current.modal,generation:modalGeneration.current};
  }
  function ownsProjectOrigin(origin: ProjectOperationOrigin) {
    return scope.current === origin.scope && modalGeneration.current === origin.generation;
  }
  function rememberOperation(value: GuiOperation) {
    setOperations(previous => ({ ...previous, [value.operation_id]: value }));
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
    const value = await bridge.projects();
    if (mounted.current) { setRecent(value.projects); setBase(value.base); }
  }
  async function finishProjectOperation(value: GuiOperation) {
    setCreationId(previous => previous === value.operation_id ? "" : previous);
    const origin = projectOperationOrigins.current[value.operation_id];
    const ownsOrigin = Boolean(origin && ownsProjectOrigin(origin));
    const ownsModal = Boolean(ownsOrigin && origin?.modal && state.current.modal === origin.modal);
    if (ownsModal && (value.status === "SUCCEEDED" || value.status === "CANCELLED" || value.kind === "import")) setModal(null);
    const completionGeneration = modalGeneration.current;
    if (value.kind === "import" && value.status === "SUCCEEDED" && value.result?.discarded) {
      const discarded = value.result.discarded;
      setImportRecovery(previous => previous?.project.project_id === discarded ? null : previous);
      setNotice(value.message || value.result.message || "Incomplete import discarded; repository and authored content preserved.");
      await readRecents();
      if (state.current.project?.project_id === discarded) await selectProject(null);
    } else if (value.status === "SUCCEEDED" && value.project) {
      if (ownsOrigin && value.kind === "create") {setName(""); setDescription(""); setRepository("");}
      else if (ownsOrigin) {setImportPath(""); setImportDescription("");}
      setImportRecovery(previous => previous?.project.project_id === value.project!.project_id ? null : previous);
      setNotice(value.message || "Project ready.");
      await readRecents();
      if (ownsOrigin && origin?.scope === scope.current && completionGeneration === modalGeneration.current && (ownsModal || state.current.modal === null)) await selectProject(value.project);
    } else if (value.kind === "import" && value.project) {
      setImportRecovery({project: value.project, error: value.error || "Import incomplete."});
      await readRecents();
    } else if (value.status === "CANCELLED") { setNotice(value.error || "Cancelled."); }
    else setError(value.error || "Project operation failed.");
    delete projectOperationOrigins.current[value.operation_id];
  }
  async function trackProjectOperation(value: GuiOperation, origin: ProjectOperationOrigin) {
    projectOperationOrigins.current[value.operation_id] = origin;
    rememberOperation(value);
    if (active(value.status) && origin.modal && !ownsProjectOrigin(origin)) {
      try {
        const cancelled = await bridge.cancelOperation(value.operation_id);
        rememberOperation(cancelled);
        if (!active(cancelled.status)) await finishProjectOperation(cancelled);
      } catch (failure) { setNotice(`Project operation continues; cancellation failed: ${errorText(failure)}`); }
    } else if (active(value.status)) setCreationId(value.operation_id);
    else await finishProjectOperation(value);
  }
  async function selectProject(selected: ProjectRef | null) {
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
  async function connect(restart = false) {
    setError("");
    try {
      const value = await (restart ? bridge.restart() : bridge.snapshot());
      if (!mounted.current) return;
      setBackend(value);
      if (value.connection === "ready") {
        setProviders(value.providers.providers);
        setProvider(previous => previous || value.providers.providers.find(item => item.available)?.provider || "");
        try { await readRecents(); } catch (failure) { setError(errorText(failure)); }
        await selectProject(state.current.project);
      } else setError(value.error || "The local backend is unavailable.");
    } catch (failure) { if (mounted.current) setError(errorText(failure)); }
  }
  useEffect(() => {
    mounted.current = true;
    void connect();
    const subscription = bridge.onDisconnect(() => { setBackend(null); setError("The local backend disconnected. Reconnect to inspect running work."); });
    return () => { mounted.current = false; void subscription.then(stop => stop()); };
  }, []);

  useEffect(() => {
    if (!ready) return;
    const timer = setInterval(() => void poll(), 450);
    return () => clearInterval(timer);
  }, [ready]);

  async function poll() {
    if (polling.current) return;
    polling.current = true;
    try {
      for (const previous of Object.values(state.current.operations).filter(item => active(item.status) && !item.operation_id.startsWith("saved-"))) {
        const value = await bridge.operation(previous.operation_id);
        if (!mounted.current) return;
        rememberOperation(value);
        if (value.kind === "conversation") {
          const conversation = Object.values(state.current.conversations).find(item => item.messages.some(message => message.operation_id === value.operation_id));
          if (conversation) mergeConversation(await bridge.conversationGet(conversation.conversation_id));
        }
        if ((value.kind === "create" || value.kind === "import") && !active(value.status)) {
          await finishProjectOperation(value);
        }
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
    if (picking) return;
    setPicking(true); setError(""); setNotice(""); setShowRecent(false);
    try {
      const path = await bridge.selectProjectDirectory();
      if (path === null) return;
      if (mode === "open") { const selected = await bridge.openProject(path); await readRecents(); await selectProject(selected); }
      else {
        setImportPath(path); setImportDescription(""); setModal("import");
      }
    } catch (failure) { setError(errorText(failure)); }
    finally { setPicking(false); }
  }
  async function resume(entry: Recent) {
    if (entry.status === "failed" || entry.import_error) {
      setShowRecent(false); setImportRecovery({project: entry, error: entry.import_error || "Import incomplete."});
      return;
    }
    try { const selected = await bridge.openProject(entry.root); await readRecents(); await selectProject(selected); }
    catch (failure) { setError(errorText(failure)); }
  }
  async function send(message: string) {
    const origin = state.current.conversations[currentConversation];
    if (!origin || !provider) { setError("Configure and select an available provider first."); return; }
    setError("");
    try { const op = await bridge.send(origin.conversation_id, message, provider); rememberOperation(op); mergeConversation(await bridge.conversationGet(origin.conversation_id)); }
    catch (failure) { setError(errorText(failure)); }
  }
  async function createProject() {
    const origin = projectOperationOrigin();
    setSubmitting(true); setError("");
    try { await trackProjectOperation(await bridge.createProject(name, description, undefined, repository || undefined), origin); }
    catch (failure) { if (ownsProjectOrigin(origin)) setError(errorText(failure)); }
    finally { if (ownsProjectOrigin(origin)) setSubmitting(false); }
  }
  async function selectRepository() {
    setPicking(true); setError("");
    try { const path = await bridge.selectProjectDirectory(); if (path !== null) setRepository(path); }
    catch (failure) { setError(errorText(failure)); }
    finally { setPicking(false); }
  }
  async function importProject() {
    const origin = projectOperationOrigin();
    setSubmitting(true); setError("");
    try {
      const value = await bridge.importProject(importPath, importDescription, provider || undefined);
      if (value.operation) await trackProjectOperation(value.operation, origin);
      else if (value.project && ownsProjectOrigin(origin)) { setModal(null); await readRecents(); await selectProject(value.project); }
    } catch (failure) { if (ownsProjectOrigin(origin)) setError(errorText(failure)); }
    finally { if (ownsProjectOrigin(origin)) setSubmitting(false); }
  }
  async function recoverImport(action: "retry" | "discard") {
    if (!importRecovery) return;
    const origin = importRecovery.project;
    const operationOrigin = projectOperationOrigin();
    setSubmitting(true); setError("");
    try {
      if (action === "retry") {
        const value = await bridge.retryImport(origin, provider || undefined);
        if (value.operation) await trackProjectOperation(value.operation, operationOrigin);
        else if (value.project) { setImportRecovery(null); await readRecents(); await selectProject(value.project); }
      } else {
        const value = await bridge.discardImport(origin);
        if (value.operation) await trackProjectOperation(value.operation, operationOrigin);
        else { setImportRecovery(null); setNotice(value.message || "Incomplete import discarded; repository and authored content preserved."); await readRecents(); }
      }
    } catch (failure) { setError(errorText(failure)); }
    finally { setSubmitting(false); }
  }
  async function closeModal() {
    const origin = projectOperationOrigins.current[creationId];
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
  async function openSummary(kind: "ideas" | "tasks") {
    if (!project) return;
    const origin = project;
    setModal(kind); setSummary(null); setSummaryProject(origin.name); setSummaryOrigin({project:origin,kind}); setLoadingMore(false); setError("");
    const generation = modalGeneration.current;
    try { const result = await bridge.summary(origin, kind); if (generation === modalGeneration.current) setSummary(result); }
    catch (failure) { if (generation === modalGeneration.current) setError(errorText(failure)); }
  }
  async function openExecution() {
    if (!project) return;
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
    if (!executionProject || selectedGroups.length === 0 || !provider) return;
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
  async function saveProvider() {
    setSubmitting(true); setError("");
    try {
      const parsed: unknown = JSON.parse(command);
      if (!Array.isArray(parsed) || !parsed.every(item => typeof item === "string")) throw new Error("Enter a JSON array containing the native executable and arguments.");
      const result = await bridge.providerConfigure(providerName, parsed);
      setProviders(result.providers); setProvider(providerName); setModal(providerReturn); setProviderReturn(null);
    } catch (failure) { setError(errorText(failure)); }
    finally { setSubmitting(false); }
  }
  const conversation = conversations[currentConversation];
  const busy = Boolean(conversation?.messages.some(message => active(message.status)));
  const currentOperation = conversation?.messages.filter(message => active(message.status)).at(-1)?.operation_id;
  const moreEntries = summary?.next_cursor !== null && summary?.next_cursor !== undefined
    ? <button type="button" disabled={loadingMore} onClick={() => void loadMore()}>{loadingMore ? "Loading…" : "Load more"}</button> : null;
  const cards = Object.values(operations).filter(item => project && item.project?.project_id === project.project_id && item.run && ["conversation", "execute"].includes(item.kind)).filter((item,index,all) => all.findIndex(other => other.run?.run_id === item.run?.run_id) === index);
  const toolbar = <div className="provider-toolbar"><label>Provider<select aria-label="Provider" value={provider} onChange={event => setProvider(event.target.value)} disabled={!ready}>
    <option value="">Select provider</option>{providers.map(item => <option key={item.provider} value={item.provider} disabled={!item.available}>{item.provider}{item.available ? "" : " (unavailable)"}</option>)}
  </select></label><button type="button" onClick={() => {setProviderReturn(null); setError(""); setModal("provider");}} disabled={!ready}>Configure provider</button></div>;
  const actions = <div className="run-cards">{cards.map(card => {
    const target = {project: card.project!, run_id: card.run!.run_id};
    const key = target.project.project_id + ":" + target.run_id;
    const run = runStatuses[key];
    const engineRun = Boolean(card.run?.engine || run?.engine);
    if (run?.discarded) return null;
    const actionPending = Object.values(operations).some(item => item.kind === "action" && item.run?.run_id === target.run_id && active(item.status));
    return <section className="run-card" key={card.operation_id} aria-label={`Run for ${target.project.name}`}><strong>{card.kind === "execute" ? "Task run" : "Conversation run"} · {target.project.name}</strong>
      <p role="status">{run?.integrated ? "Changes applied" : (run?.status || card.status) + " · changes remain isolated"}</p>
      {card.error && <p role="alert">{card.error}</p>}
      <div className="button-row">{active(run?.status || card.status) ? <button disabled={actionPending} onClick={() => void actOnRun(target, "cancel")}>Cancel run</button> : engineRun ? <p>Task history retained.</p> : <>
        {run?.status === "SUCCEEDED" && !run.integrated && <button disabled={actionPending} onClick={() => void actOnRun(target, "apply")}>Apply Changes</button>}
        <button disabled={actionPending} onClick={() => {setDiscardTarget(target); setDiscardSummary("Reviewed this run and retained its outcome."); setModal("discard");}}>Discard</button>
      </>}</div></section>;
  })}</div>;

  return <><div className="app-shell" inert={modal !== null} data-gui-ready={ready ? "true" : "false"} data-page={project ? "project" : "main"}>
    <aside className="sidebar"><button className="brand" aria-label="Main page" onClick={() => void selectProject(null).catch(failure => setError(errorText(failure)))}><img src={reference} alt="Corinthos — four-column temple and silver wordmark" /></button>
      <nav aria-label={project ? "Project navigation" : "Main navigation"}>{project ? <>
        <p className="project-name" title={project.root}>{project.name}</p>
        <button onClick={() => void openSummary("ideas")}>Idea List</button><button onClick={() => void openSummary("tasks")}>Task List</button><button onClick={() => void openExecution()} disabled={!ready}>Execute Task</button>
      </> : <>
        <button onClick={() => {setError(""); setModal("create");}} disabled={!ready}>Create Project</button>
        <button aria-expanded={showRecent} onClick={() => {setShowRecent(!showRecent); if (!showRecent) void readRecents().catch(failure => setError(errorText(failure)));}} disabled={!ready || picking}>Resume Project</button>
        {showRecent && <div className="recents" role="group" aria-label="Recent projects">{recent.slice(0,10).map((entry, index) => <button key={entry.root + index} disabled={!entry.available} onClick={() => void resume(entry)} title={entry.root}><strong>{entry.name}</strong><small>{entry.available ? entry.import_error || entry.status === "failed" ? "Import incomplete" : entry.root : "Unavailable — choose another folder"}</small></button>)}<button className="choose-other" onClick={() => void pick("open")}>... <span>Choose Other</span></button></div>}
        <button onClick={() => void pick("import")} disabled={!ready || picking}>Import Project</button>
      </>}</nav>
      <footer><button className="update-button" onClick={() => {setError(""); setModal("update");}}>Update</button><small>{backend?.desktop.version || "Corinthos"} · {ready ? "Connected" : "Connecting"}</small></footer>
    </aside>
    <main>{!ready && <div className="connection-state" role="status">{error || "Connecting to the local backend…"}<button onClick={() => void connect(true)}>Reconnect</button></div>}
      {picking && <p className="notice" role="status">Choose a local project folder. Cancel leaves the project unchanged.</p>}
      {notice && <p className="notice" role="status">{notice}<button aria-label="Dismiss notice" onClick={() => setNotice("")}>×</button></p>}
      {error && ready && <p className="error-banner" role="alert">{error}<button aria-label="Dismiss error" onClick={() => setError("")}>×</button></p>}
      {importRecovery && <section className="notice" aria-label="Incomplete project import"><strong>Import incomplete · {importRecovery.project.name}</strong><p>{importRecovery.error}</p>{creationId && <p role="status">{operations[creationId]?.phase || "Working"}</p>}<div className="button-row"><button disabled={submitting || Boolean(creationId)} onClick={() => void recoverImport("retry")}>Retry import</button>{importRecovery.project.status !== "ready" && <button disabled={submitting || Boolean(creationId)} onClick={() => void recoverImport("discard")}>Discard incomplete import</button>}</div></section>}
      {project?.repository ? <p className="copy-note">Repository: <span title={project.repository}>{project.repository}</span></p> : project?.import_source && <p className="copy-note">Independent working copy · original source preserved at <span title={project.import_source}>{project.import_source}</span></p>}
      <ConversationView key={currentConversation || scope.current} title={project ? `This is the ${project.name} project page` : "Welcome to Corinthos"} messages={conversation?.messages || []} busy={busy || !ready || !conversation} error={conversation?.omitted ? "Older messages were omitted from this bounded view." : undefined} onSend={message => void send(message)} onCancel={currentOperation ? () => void bridge.cancelOperation(currentOperation).then(rememberOperation).catch(failure => setError(errorText(failure))) : undefined} toolbar={toolbar} actions={actions} />
    </main>
  </div>
  {modal && <Modal title={modal === "create" ? "Create Project" : modal === "import" ? "Import Project" : modal === "execute" ? `Execute Task — ${summaryProject}` : modal === "provider" ? "Configure provider" : modal === "update" ? "Update Corinthos" : modal === "discard" ? "Discard isolated run" : `${modal === "ideas" ? "Idea List" : "Task List"} — ${summaryProject}`} onClose={() => void closeModal()}>
    {error && <p role="alert">{error}</p>}
    {modal === "create" && <form onSubmit={event => {event.preventDefault(); void createProject();}}>
      <label htmlFor="project-name">Project name</label><input id="project-name" value={name} maxLength={80} required disabled={Boolean(creationId)} onChange={event => setName(event.target.value)} />
      <label htmlFor="project-description">Project description</label><textarea id="project-description" value={description} maxLength={4000} disabled={Boolean(creationId)} onChange={event => setDescription(event.target.value)} />
      <p className="destination">Project data: <span>{base}</span></p>
      <p className="destination">Repository: <span>{repository || "Select now or register one later"}</span></p><button type="button" disabled={picking || Boolean(creationId)} onClick={() => void selectRepository()}>Select repository</button>
      {creationId && <p role="status">{operations[creationId]?.phase || "Preparing"}{operations[creationId]?.cancel_requested ? " · cancellation pending" : ""}</p>}
      <div className="button-row"><button type="button" onClick={() => void closeModal()}>Cancel</button><button className="primary" disabled={submitting || Boolean(creationId)} type="submit">Create Project</button></div>
    </form>}
    {modal === "import" && <form onSubmit={event => {event.preventDefault(); void importProject();}}><p className="destination">Repository: <span>{importPath}</span></p><p>The repository stays in this folder. Corinthos stores project context and workflow history separately.</p><label htmlFor="import-description">Project description</label><textarea id="import-description" value={importDescription} maxLength={4000} disabled={Boolean(creationId)} onChange={event => setImportDescription(event.target.value)} />{creationId && <p role="status">{operations[creationId]?.phase || "Importing"}{operations[creationId]?.cancel_requested ? " · cancellation pending" : ""}</p>}<div className="button-row"><button type="button" onClick={() => void closeModal()}>Cancel</button><button className="primary" disabled={submitting || Boolean(creationId)}>Import selected project</button></div></form>}
    {modal === "provider" && <form onSubmit={event => {event.preventDefault(); void saveProvider();}}><p>Use an installed native executable that accepts the prompt on standard input. Provider sign-in uses its own normal configuration.</p><label htmlFor="provider-name">Provider name</label><input id="provider-name" value={providerName} maxLength={64} required onChange={event => setProviderName(event.target.value)} /><label htmlFor="provider-command">Executable and arguments (JSON array)</label><textarea id="provider-command" value={command} required placeholder={'["C:\\Tools\\provider.exe", "argument"]'} onChange={event => setCommand(event.target.value)} /><div className="button-row"><button type="button" onClick={() => void closeModal()}>Cancel</button><button className="primary" disabled={submitting}>Save provider</button></div></form>}
    {modal === "update" && <ProductUpdate methods={backend?.connection === "ready" ? backend.handshake.methods : []} />}
    {(modal === "ideas" || modal === "tasks") && <>{!summary && !error ? <p role="status">Reading current project content…</p> : summary?.empty ? <p className="empty">Nothing Yet</p> : <ul className="summary-list">{summary?.items.map((item,index) => <li key={index}>{item}</li>)}</ul>}{moreEntries}</>}
    {modal === "execute" && <>{!summary && !error ? <p role="status">Reading implementation groups…</p> : summary && !summary.groups?.length && !moreEntries ? <p className="empty">Nothing Yet</p> : summary?.groups?.length ? <><p>Choose the groups to execute for {executionProject?.name}.</p><ul className="summary-list">{summary.groups.map(group => <li key={group.id}><label style={{display:"flex",alignItems:"center",gap:"0.7rem"}}><input style={{width:"auto"}} type="checkbox" checked={selectedGroups.includes(group.id)} onChange={event => setSelectedGroups(previous => event.target.checked ? [...previous, group.id] : previous.filter(id => id !== group.id))} />{group.title} · {group.status}</label></li>)}</ul>{!provider && <p>Select a provider before executing groups. <button type="button" onClick={() => {setProviderReturn("execute"); setModal("provider");}}>Configure provider</button></p>}<div className="button-row"><button type="button" onClick={() => void closeModal()}>Cancel</button><button className="primary" disabled={submitting || selectedGroups.length === 0 || !provider} onClick={() => void executeTasks()}>Execute selected groups</button></div></> : summary && <p>No executable groups on this page.</p>}{moreEntries}</>}
    {modal === "discard" && discardTarget && <form onSubmit={event => {event.preventDefault(); void actOnRun(discardTarget, "discard", discardSummary);}}><p>Discard the isolated output for <strong>{discardTarget.project.name}</strong>. Existing project files are preserved.</p><label htmlFor="discard-summary">Retained outcome summary</label><textarea id="discard-summary" value={discardSummary} required maxLength={2048} onChange={event => setDiscardSummary(event.target.value)} /><div className="button-row"><button type="button" onClick={() => void closeModal()}>Cancel</button><button className="primary">Discard</button></div></form>}
  </Modal>}
  </>;
}
