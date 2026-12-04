# SPDX-License-Identifier: MPL-2.0
"""Graph-first technical analysis with source-bound reusable Markdown history."""

import hashlib
import json
from importlib.resources import files
from pathlib import Path

from corinthos.engine.execution_context import ExecutionContext, new_id
from corinthos.engine.provider import provider_for
from corinthos.engine.store import EngineStore, now
from corinthos.engine.workflow import CoreEngine, require_active
from corinthos.filesystem import plain_path
from corinthos.providers import command_for


def _inputs(root):
    store = EngineStore(root)
    documents = {"analysis_contract": 2, "repository": str(store.source_root)}
    for name in ("context/PROJECT.md", "context/DECISIONS.md", "AGENTS.md", "CLAUDE.md"):
        path = root / name
        plain_path(path, file=True)
        if path.is_file():
            if path.stat().st_size > 65_536:
                raise ValueError("Compact oversized analysis inputs before importing.")
            documents[name] = path.read_text(encoding="utf-8")
    with store.connect() as db:
        owned = dict(db.execute("SELECT path,sha256 FROM project_files"))
    for name in ("ARCHITECTURE.md", "CURRENT_STATE.md", "ANALYSIS.md"):
        relative = "context/" + name
        path = root / relative
        plain_path(path, file=True)
        if path.is_file():
            if path.stat().st_size > 65_536:
                raise ValueError("Compact oversized analysis inputs before importing.")
            data = path.read_bytes()
            documents[relative] = (
                "owned-generated-output"
                if hashlib.sha256(data).hexdigest() == owned.get(relative)
                else data.decode("utf-8")
            )
    documents["decisions"] = store.list("decision")
    resources = files("corinthos.resources")
    local = root / "agents/skills/analyze-project/SKILL.md"
    plain_path(local, file=True)
    documents["analysis_skill"] = (
        local.read_text(encoding="utf-8")
        if local.is_file()
        else resources.joinpath("blueprint/.agents/skills/analyze-project/SKILL.md").read_text(
            encoding="utf-8"
        )
    )
    documents["analysis_profile"] = json.loads(
        resources.joinpath("workflows/cor3.json").read_text(encoding="utf-8")
    )["stages"]["analyze-project"]
    return hashlib.sha256(json.dumps(documents, sort_keys=True).encode()).hexdigest()


def analyze_project(
    project,
    provider=None,
    *,
    cancelled=lambda: False,
    native_context=None,
    provider_binding=None,
    progress=None,
):
    progress = progress or (lambda phase, percentage: None)
    root = Path(project["root"])
    store = EngineStore(root)
    restoring = project.get("_restoring_analysis") is True
    require_active(store, stage="analyze-project", restoring_analysis=restoring, bound=True)
    if not store.repository:
        raise ValueError("Select a repository before analyzing the project.")
    options = {"restoring_analysis": True} if restoring else {}
    with CoreEngine(root, **options) as engine:
        engine._external_cancelled = cancelled
        progress("Preparing project graph", 20)
        service = engine._graph(store.source_root)
        snapshot = service.ensure()
        progress("Project graph ready", 30)
        inputs = _inputs(root)
        with store.connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS project_analyses "
                "(id INTEGER PRIMARY KEY, source_fingerprint TEXT, input_fingerprint TEXT, "
                "provider TEXT, documents TEXT, metadata TEXT)"
            )
            previous = db.execute(
                "SELECT documents,metadata FROM project_analyses WHERE source_fingerprint=? "
                "AND input_fingerprint=? AND provider=? ORDER BY id DESC LIMIT 1",
                (snapshot["fingerprint"], inputs, provider or "static"),
            ).fetchone()
        if previous:
            progress("Reusing verified analysis", 85)
            return {
                "documents": json.loads(previous[0]),
                "metadata": {**json.loads(previous[1]), "reused": True},
            }
        if cancelled():
            raise RuntimeError("Project analysis cancelled; retained import can be retried.")
        engine._provider_name = provider or "command"
        # Import owns run.lock; explicit context avoids recursively acquiring that lock.
        context = ExecutionContext(store.project_id, new_id(), str(store.source_root))
        store.new_run(context, purpose="analysis")
        try:
            request = engine.context("analyze-project", context=context)
        finally:
            store.finish_run(context.run_id, "prepared")
        graph = request["graph"]
        progress("Analysis context ready", 45)
        metadata = {
            "project_id": store.project_id,
            "repository": str(store.source_root),
            "source_revision": snapshot["source_revision"],
            "source_fingerprint": snapshot["fingerprint"],
            "input_fingerprint": inputs,
            "graph_generation": snapshot["generation"],
            "graphify_version": snapshot["graphify_version"],
            "created_at": now(),
            "provider": provider or "static",
            "requested_model": request["requested_model"],
            "actual_model": None,
            "reused": False,
        }
        if provider:
            progress("Analyzing project", 60)
            if native_context is not None:
                from corinthos.native_provider import NativeProvider

                command = NativeProvider.from_capture(native_context)
            else:
                command = command_for(provider)
            response = provider_for(command, name=provider, binding=provider_binding).run(
                request, str(store.source_root), cancelled=cancelled
            )
            engine.result(request["request_id"], response)
            if response["status"] != "success":
                raise ValueError(response["report"] or "Project analysis needs input.")
            report = response["report"]
            model = response.get("model")
            if isinstance(model, str) and len(model) <= 256:
                metadata["actual_model"] = model
        else:
            progress("Preparing structural analysis", 60)
            structural_status = (
                "Graphify's file classifier found no supported code. No code graph was extracted. "
                if snapshot.get("no_code")
                else "Graphify extracted the repository's code structure. "
            )
            report = (
                "## Static technical findings\n\n"
                + structural_status
                + "No model inference was run; "
                "business intent comes from the owner's PROJECT.md description.\n\n" + graph["text"]
            )
            engine.result(request["request_id"], {"status": "success", "report": report})
        progress("Checking analysis freshness", 80)
        if service.ensure()["fingerprint"] != snapshot["fingerprint"] or _inputs(root) != inputs:
            raise ValueError("Analysis inputs changed; retry the retained import.")
        provenance = "\n".join(f"- {key}: {value}" for key, value in metadata.items())
        text = (
            "# Project Analysis\n\n"
            + report
            + "\n\n## Verification boundary\n\nNo tests were executed by this static import. "
            "A code graph is structural evidence, not proof of runtime correctness.\n\n"
            "## Provenance\n\n" + provenance + "\n"
        )
        documents = {
            "ANALYSIS.md": text,
            "ARCHITECTURE.md": "# Architecture\n\n"
            + report
            + "\n\nDetailed source provenance is retained in ANALYSIS.md.\n",
            "CURRENT_STATE.md": (
                "# Current State\n\nStatic project import completed at "
                + metadata["created_at"]
                + ". The registered repository was analyzed without executing its scripts.\n\n"
                "No tests were executed by this static import. Runtime behavior and deployment "
                "remain unverified; source structure and findings are in ANALYSIS.md.\n"
            ),
        }
        with store.connect() as db:
            db.execute(
                "INSERT INTO project_analyses "
                "(source_fingerprint,input_fingerprint,provider,documents,metadata) VALUES(?,?,?,?,?)",
                (
                    snapshot["fingerprint"],
                    inputs,
                    provider or "static",
                    json.dumps(documents),
                    json.dumps(metadata),
                ),
            )
        progress("Analysis prepared", 85)
        return {"documents": documents, "metadata": metadata}
