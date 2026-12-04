// SPDX-License-Identifier: MPL-2.0
import { useEffect, useRef, useState } from "react";
import { bridge, type GuiOperation, type IntegrationSnapshot, type ProjectRef, type RepositoryMode, type RepositorySnapshot, type RestoreInspection } from "./bridge";

const active = (value?: GuiOperation) => value?.status === "STARTING" || value?.status === "RUNNING";
const text = (error: unknown) => error instanceof Error ? error.message : String(error);
export const modeLabels: Record<RepositoryMode, string> = {repo_owner:"Repo Owner",repo_collaborator:"Repo Collaborator",no_repo:"No Repo"};
type Operations = {operations: Record<string, GuiOperation>; onOperation: (value: GuiOperation) => void};
export type RestoreDraft = {project:ProjectRef;action:"inspect"|"restore"|"purge";options?:{strategy?:"maintain"|"update";repository?:string;atlas_slot?:number};inspection?:RestoreInspection|null;slot?:number};
type RestoreRequest = {draft:RestoreDraft;operationId?:string;pending:boolean;error?:string;reopened?:boolean};

function useOperation(props: Operations, completed: (value: GuiOperation) => void | Promise<void>, request?:RestoreRequest) {
  const [identity, setIdentity] = useState(request?.operationId || "");
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");
  const restored = request?.reopened && request.draft.action==="restore" && request.operationId && props.operations[request.operationId]?.status==="SUCCEEDED" && props.operations[request.operationId]?.project;
  const seen = useRef(new Set<string>(restored && request?.operationId ? [request.operationId] : []));
  const alive = useRef(true);
  const startingRef = useRef(false);
  useEffect(() => {alive.current=true; return () => {alive.current=false;};}, []);
  const operation = props.operations[identity];
  useEffect(()=>{if(request?.operationId)setIdentity(request.operationId);},[request?.operationId]);
  useEffect(() => {
    if (!operation || active(operation) || seen.current.has(identity)) return;
    seen.current.add(identity);
    if (operation.status !== "SUCCEEDED") setError(operation.error || "The operation did not complete. Retained data is available for retry.");
    else void Promise.resolve(completed(operation)).catch(failure => {if(alive.current)setError(text(failure));});
  }, [identity, operation, completed]);
  async function start(request: () => Promise<GuiOperation>) {
    if (startingRef.current || active(operation)) return;
    startingRef.current=true; setStarting(true); setError("");
    try {const value=await request(); props.onOperation(value); if(alive.current)setIdentity(value.operation_id);}
    catch(failure){if(alive.current)setError(text(failure));}
    finally {startingRef.current=false;if(alive.current)setStarting(false);}
  }
  const status = <>{(error || request?.error) && <p role="alert">{error || request?.error}</p>}{request?.pending && <p role="status">Starting project operation...</p>}{active(operation) && <div role="status"><p>{operation.phase}</p>{operation.result?.login_url && <p>Sign in at <a href={operation.result.login_url} target="_blank" rel="noreferrer">{operation.result.login_url}</a>{operation.result.user_code && <> with code <strong>{operation.result.user_code}</strong></>}</p>}<button type="button" disabled={operation.cancel_requested} onClick={() => void bridge.cancelOperation(operation.operation_id).then(props.onOperation).catch(failure => setError(text(failure)))}>{operation.cancel_requested ? "Cancellation pending" : "Cancel operation"}</button></div>}</>;
  return {start, busy:starting || request?.pending || active(operation), status};
}

export function DeleteProject(props: Operations & {project: ProjectRef; onClose: () => void}) {
  const operation=useOperation(props, () => props.onClose());
  return <><p>Move <strong>{props.project.name}</strong> to Corinthos Trash? Its context, source and history are retained. Running work must finish or be cancelled first.</p><p>The Atlas slot becomes available. Restoring this project keeps all old tasks stopped.</p>{props.project.repository_mode === "no_repo" && <p>Its Repo Simulation stays in Corinthos until you choose Permanently Delete from Trash.</p>}{operation.status}<div className="button-row"><button type="button" onClick={props.onClose}>Cancel</button><button type="button" className="primary" disabled={operation.busy} onClick={() => void operation.start(() => bridge.lifecycle(props.project,"trash"))}>Move to Trash</button></div></>;
}

export function RestoreProject(props: Operations & {slot?: number; initialRequest?:RestoreRequest; onRequest?:(draft:RestoreDraft)=>Promise<GuiOperation>; onRestored: (project: ProjectRef) => Promise<void>; onClose: () => void}) {
  const [entries,setEntries]=useState<ProjectRef[]>([]);
  const [loading,setLoading]=useState(true);
  const [loadError,setLoadError]=useState("");
  const [cursor,setCursor]=useState<number|null>(null);
  const [revision,setRevision]=useState<string>();
  const [selected,setSelected]=useState<ProjectRef|null>(props.initialRequest?.draft.project || null);
  const [inspection,setInspection]=useState<RestoreInspection|null>(props.initialRequest?.draft.inspection || null);
  const [repository,setRepository]=useState<string|undefined>(props.initialRequest?.draft.options?.repository);
  const [retryUpdate,setRetryUpdate]=useState(Boolean(props.initialRequest?.draft.inspection?.analysis_incomplete));
  const [confirmPurge,setConfirmPurge]=useState(false);
  const [picking,setPicking]=useState(false);
  const alive=useRef(true);
  const selection=useRef(0);
  useEffect(() => {alive.current=true;return () => {alive.current=false;selection.current++;};},[]);
  async function load(more=false) {
    setLoading(true);setLoadError("");
    try {
      const page=await bridge.trash(more && cursor!==null?cursor:0,more?revision:undefined);
      if(!alive.current)return;
      if(page.changed)throw new Error("Trash changed while loading. Reload the list.");
      setEntries(previous=>{
        if(!more)return page.projects;
        const previousIds=new Set(previous.map(row=>row.project_id));
        return [...previous,...page.projects.filter(item=>!previousIds.has(item.project_id))];
      });
      setCursor(page.next_cursor);setRevision(page.revision);
    }catch(failure){if(alive.current)setLoadError(text(failure));}
    finally{if(alive.current)setLoading(false);}
  }
  useEffect(()=>{void load();},[]);
  const operation=useOperation(props, async value => {
    if(value.result?.inspection){setInspection(value.result.inspection);setRetryUpdate(Boolean(value.result.inspection.analysis_incomplete));return;}
    if(value.result?.analysis_incomplete){setRetryUpdate(true);setLoadError("Source updated, but technical analysis is incomplete. The project remains in Trash. Retry Update to refresh it.");return;}
    if(value.result?.action==="purge"){setSelected(null);setInspection(null);setConfirmPurge(false);await load();return;}
    if(value.project){const request=selection.current;await props.onRestored(value.project);if(alive.current && request===selection.current)props.onClose();}
  },props.initialRequest);
  function start(project:ProjectRef,action:RestoreDraft["action"],options?:RestoreDraft["options"]) {
    const draft:RestoreDraft={project,action,options,inspection,slot:props.slot};
    return operation.start(()=>props.onRequest ? props.onRequest(draft) : options ? bridge.lifecycle(project,action,options) : bridge.lifecycle(project,action));
  }
  function choose(project: ProjectRef) {
    selection.current++;setSelected(project);setInspection(null);setRepository(undefined);setRetryUpdate(false);setConfirmPurge(false);setLoadError("");
    void start(project,"inspect");
  }
  async function pick() {
    if(!selected || picking || operation.busy)return;
    const project=selected, request=selection.current;
    setPicking(true);setLoadError("");
    try {const path=await bridge.selectProjectDirectory();if(path!==null && alive.current && request===selection.current){setRepository(path);setInspection(null);await start(project,"inspect",{repository:path});}}
    catch(failure){if(alive.current)setLoadError(text(failure));}
    finally{if(alive.current)setPicking(false);}
  }
  const busy=operation.busy || picking;
  const completed = props.initialRequest?.draft.action==="restore" && props.initialRequest.operationId ? props.operations[props.initialRequest.operationId] : undefined;
  if(props.initialRequest?.reopened && completed?.status==="SUCCEEDED" && completed.project)return <><p><strong>{completed.project.name}</strong></p><p role="status">{completed.phase || "Project restored."}</p><button type="button" onClick={props.onClose}>Close</button></>;
  if(!selected)return <>{loadError && <p role="alert">{loadError}</p>}{loading?<p role="status">Reading Corinthos Trash…</p>:entries.length===0?<p className="empty">Nothing Yet</p>:<ul className="summary-list restore-list">{entries.map(project=><li key={project.project_id}><button type="button" disabled={busy} onClick={()=>choose(project)}>{project.name}<span>{project.repository_mode ? modeLabels[project.repository_mode] : "Retained project"}{project.status==="unavailable"?" · recovery required":""}</span></button></li>)}</ul>}{loadError && <button type="button" disabled={loading} onClick={()=>void load()}>Reload Trash</button>}{cursor!==null && <button type="button" disabled={loading} onClick={()=>void load(true)}>Load more</button>}</>;
  return <><p><strong>{selected.name}</strong></p>{loadError && <p role="alert">{loadError}</p>}{operation.status}{props.initialRequest?.error && <button type="button" disabled={busy} onClick={()=>void start(props.initialRequest!.draft.project,props.initialRequest!.draft.action,props.initialRequest!.draft.options)}>Retry project operation</button>}
    {confirmPurge ? <><p>Permanently delete this project's managed Corinthos data, context and history? {selected.repository_mode==="no_repo"?"Its Repo Simulation source and Git history will also be deleted. This may be the only source copy.":"Its external repository is preserved."}</p><div className="button-row"><button type="button" disabled={busy} onClick={()=>setConfirmPurge(false)}>Cancel</button><button type="button" className="primary" disabled={busy} onClick={()=>void start(selected,"purge")}>Permanently Delete</button></div></>
    : <>{inspection?.identified ? <><p className="destination">Repository: <span>{inspection.repository}</span></p>{inspection.remote_error && <p role="alert">{inspection.remote_error} You can maintain the retained local version.</p>}{inspection.update_available && <p>GitHub main differs from this local checkout. Choose which version to restore.</p>}{(inspection.update_available || retryUpdate) && <p>If the normal update fails, the local code checkout will be replaced with GitHub main. Local-only changes, commits and files inside that checkout may be lost. Corinthos-authored project descriptions and historical decisions are retained.</p>}<p>Old tasks stay stopped. Maintaining the local version preserves context, graphs and task history unchanged.</p><div className="button-row"><button type="button" disabled={busy || retryUpdate} onClick={()=>void start(selected,"restore",{strategy:"maintain",repository,atlas_slot:props.slot})}>{inspection.mode==="no_repo"?"Restore Project":"Maintain Local Version"}</button>{inspection.mode!=="no_repo" && (inspection.update_available || retryUpdate) && <button type="button" className="primary" disabled={busy || !inspection.remote_head} onClick={()=>void start(selected,"restore",{strategy:"update",repository,atlas_slot:props.slot})}>{retryUpdate?"Retry Update":"Update Local Version"}</button>}</div></> : !busy && <p role="alert">Project identification failed.</p>}
      <div className="button-row"><button type="button" disabled={busy || inspection?.mode==="no_repo"} onClick={()=>void pick()}>Select New Path</button><button type="button" disabled={busy} onClick={()=>setConfirmPurge(true)}>Permanently Delete</button><button type="button" onClick={props.onClose}>Cancel</button></div>
      <button type="button" disabled={busy} onClick={()=>{selection.current++;setSelected(null);setInspection(null);setLoadError("");}}>Back to Trash</button></>}
  </>;
}

export function RepositoryProject(props: Operations & {project: ProjectRef}) {
  const [snapshot,setSnapshot]=useState<RepositorySnapshot|null>(null);
  const [integrations,setIntegrations]=useState<IntegrationSnapshot|null>(null);
  const [mode,setMode]=useState<RepositoryMode>("repo_collaborator");
  const [selected,setSelected]=useState<string[]>([]);
  const [loading,setLoading]=useState(true);
  const [error,setError]=useState("");
  const [loadingMore,setLoadingMore]=useState(false);
  const alive=useRef(true);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
  async function load() {
    setLoading(true);setError("");setSelected([]);
    const values=await Promise.allSettled([bridge.repository(props.project),bridge.integrations(props.project)]);
    if(!alive.current)return;
    if(values[0].status==="fulfilled"){setSnapshot(values[0].value);setMode(values[0].value.mode);}
    else setError(text(values[0].reason));
    if(values[1].status==="fulfilled")setIntegrations(values[1].value);
    else {const failure=values[1].reason;setError(previous=>[previous,text(failure)].filter(Boolean).join(" "));}
    setLoading(false);
  }
  useEffect(()=>{void load();},[props.project.project_id]);
  const operation=useOperation(props, async()=>{setSelected([]);await load();});
  const busy=loading || loadingMore || operation.busy;
  async function loadMore() {
    const current=integrations;
    if(busy || current?.next_cursor===null || current?.next_cursor===undefined)return;
    setLoadingMore(true);setError("");
    try {
      const page=await bridge.integrations(props.project,current.next_cursor);
      if(!alive.current)return;
      if(page.project_id!==current.project_id || page.generation!==current.generation)throw new Error("Repository configuration changed. Refresh its status before continuing.");
      const previousIds=new Set(current.candidates.map(row=>row.id));
      setIntegrations({...page,candidates:[...current.candidates,...page.candidates.filter(item=>!previousIds.has(item.id))]});
    }catch(failure){if(alive.current)setError(text(failure));}
    finally{if(alive.current)setLoadingMore(false);}
  }
  const selectedCandidates=(integrations?.candidates || []).filter(candidate=>selected.includes(candidate.id) && candidate.status==="awaiting_authorization" && !candidate.archived).map(candidate=>candidate.id);
  return <>{error && <p role="alert">{error}</p>}{operation.status}{loading && <p role="status">Reading repository configuration…</p>}{snapshot && <><p className="destination">Source: <span>{snapshot.repository || "No source registered"}</span></p><label htmlFor="repository-policy">Repository mode</label><select id="repository-policy" value={mode} disabled={busy} onChange={event=>setMode(event.target.value as RepositoryMode)}>{(Object.keys(modeLabels) as RepositoryMode[]).map(value=><option key={value} value={value} disabled={(value==="no_repo")!==(snapshot.source_kind==="managed-local")}>{modeLabels[value]}</option>)}</select><p>{mode==="no_repo"?"Validated changes integrate into local main in Repo Simulation. No GitHub connection is used.":mode==="repo_owner"?"After tests, you authorize selected candidate merges into GitHub main. GitHub permissions and repository rules still apply.":"Each orchestrator publishes its own pull request and waits for the repository maintainer. Corinthos does not merge upstream main."}</p>{snapshot.source_kind==="managed-local" && <p>Connecting this source to GitHub requires an explicit source migration. Import a connected repository separately to preserve this local source.</p>}{mode!==snapshot.mode && <button type="button" disabled={busy} onClick={()=>void operation.start(()=>bridge.repositoryAction(props.project,"configure",mode))}>Save repository mode</button>}
    {snapshot.mode!=="no_repo" && <section className="repository-section" aria-label="GitHub connection"><h3>GitHub connection</h3><p>{snapshot.github.connected?`${snapshot.github.account_login || "Connected account"} · ${snapshot.github.full_name || "Repository"} · ${snapshot.github.role || "Role unavailable"}`:"GitHub identity has not been verified."}</p>{snapshot.github.error && <p role="alert">{snapshot.github.error}</p>}<p>GitHub access is separate from your AI provider subscription.</p><div className="button-row"><button type="button" disabled={busy} onClick={()=>void operation.start(()=>bridge.repositoryAction(props.project,"connect"))}>Connect GitHub</button><button type="button" disabled={busy} onClick={()=>void operation.start(()=>bridge.repositoryAction(props.project,"verify"))}>Verify GitHub access</button></div></section>}
    </>}
    {integrations && <section className="repository-section" aria-label="Integration candidates"><h3>Integration candidates</h3>{integrations.candidates.length===0?<p className="empty">Nothing Yet</p>:<ul className="summary-list">{integrations.candidates.map(candidate=><li key={candidate.id}>{candidate.status==="awaiting_authorization" && !candidate.archived && snapshot?.mode==="repo_owner"?<label className="candidate-selection"><input type="checkbox" disabled={busy} checked={selected.includes(candidate.id)} onChange={event=>setSelected(previous=>event.target.checked?[...previous,candidate.id]:previous.filter(id=>id!==candidate.id))}/>{candidate.title || candidate.group_id || candidate.id}</label>:<strong>{candidate.title || candidate.group_id || candidate.id}</strong>}<p>{candidate.archived && "Archived: "}{candidate.status.replaceAll("_"," ")}</p>{candidate.candidate && <code>{candidate.candidate.slice(0,12)}</code>}{candidate.pr_url && /^https:\/\/github\.com\//.test(candidate.pr_url) && <p><a href={candidate.pr_url} target="_blank" rel="noreferrer">View pull request</a></p>}{candidate.error && <p role="alert">{candidate.error}</p>}</li>)}</ul>}{integrations.next_cursor!==null && integrations.next_cursor!==undefined && <button type="button" disabled={busy} onClick={()=>void loadMore()}>{loadingMore?"Loading candidates...":"Load more candidates"}</button>}{snapshot?.mode==="repo_owner" && selectedCandidates.length>0 && <><p>This authorizes merging the selected tested candidates into <strong>{snapshot.github.full_name || "the bound GitHub repository"}/{snapshot.base_branch}</strong>. Corinthos rechecks their source, account, tests and base before merging.</p><button type="button" className="primary" disabled={busy || !snapshot.github.connected || !snapshot.github.can_merge} onClick={()=>void operation.start(()=>bridge.authorizeIntegrations(props.project,selectedCandidates))}>Authorize selected merges</button></>}</section>}
    <div className="button-row"><button type="button" disabled={busy} onClick={()=>void load()}>Refresh repository status</button>{snapshot?.mode==="repo_owner" && <button type="button" disabled={busy || !snapshot.github.connected} onClick={()=>void operation.start(()=>bridge.reconcileIntegrations(props.project))}>Refresh merge outcomes</button>}</div>
  </>;
}
