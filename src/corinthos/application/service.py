# SPDX-License-Identifier: MPL-2.0
"""Explicit operations; no built-in development stages or project governance."""

import inspect
import json
import platform
from pathlib import Path

from corinthos import (
    __version__,
    continuity,
    gui,
    provider_service,
    providers,
    runtime,
    updater,
    workspace,
)
from corinthos.engine import api as engine_api
from corinthos.errors import IntegrityError
from corinthos.skills import list_skills, show_skill
from corinthos.user_state import update_state


def projects_list():
    from corinthos.projects import projects_list as list_projects

    return list_projects()


def _remember(project):
    def transform(value):
        rows = value.get("projects", [])
        rows = [row for row in rows if isinstance(row, dict) and row.get("root") != project["root"]]
        hint = {
            key: project[key]
            for key in ("root", "project_id", "workspace_format", "name")
            if key in project
        }
        result = {"version": 1, "projects": [hint, *rows][:64]}
        while len(json.dumps(result).encode()) > 120000:
            result["projects"].pop()
        return result

    update_state("recent-projects.json", {"version": 1, "projects": []}, transform)
    return project


def project_init(root):
    return _remember(workspace.initialize(root))


def project_open(root):
    return _remember(workspace.open_project(root))


def diagnostics():
    return {
        "python_implementation": platform.python_implementation(),
        "python_version": platform.python_version(),
        "workspace_format": workspace.WORKSPACE_FORMAT,
        "gui_pages": ["main", "project", "definitions"],
    }


OPERATIONS = {
    "engine.status": engine_api.status,
    "engine.report": engine_api.report,
    "system.version": lambda: {"version": __version__},
    "system.diagnostics": diagnostics,
    "project.init": project_init,
    "project.open": project_open,
    "project.status": workspace.status,
    "projects.list": projects_list,
    "providers.status": lambda root=None: {"providers": providers.show_providers(root)},
    "provider.configure": providers.configure_provider,
    "provider.settings": provider_service.get,
    "provider.connect": provider_service.connect,
    "provider.refresh": provider_service.refresh,
    "provider.disconnect": provider_service.disconnect,
    "provider.model": provider_service.set_model,
    "provider.operation": gui.operation_get,
    "skill.list": lambda root: {"skills": list_skills(root)},
    "skill.show": show_skill,
    "skill.run": runtime.start,
    "run.get": runtime.get,
    "run.list": lambda root: {"runs": runtime.list_runs(root)},
    "run.cancel": runtime.cancel,
    "run.integrate": runtime.integrate,
    "run.discard": runtime.discard,
    "continuity.show": continuity.show,
    "continuity.save": continuity.save,
    "cleanup": continuity.cleanup,
    "update.check": updater.update_check,
    "update.start": updater.update_start,
    "update.status": updater.update_status,
    "update.finish": updater.update_finish,
    "gui.projects": gui.projects,
    "gui.atlas": gui.atlas,
    "gui.providers.get": provider_service.get,
    "gui.provider.connect": provider_service.connect,
    "gui.provider.refresh": provider_service.refresh,
    "gui.provider.disconnect": provider_service.disconnect,
    "gui.provider.models.set": provider_service.set_model,
    "gui.create": gui.create,
    "gui.open": gui.open_selected,
    "gui.import": gui.import_selected,
    "gui.operation.get": gui.operation_get,
    "gui.operation.cancel": gui.operation_cancel,
    "gui.conversation.open": gui.conversation_open,
    "gui.conversation.get": gui.conversation_get,
    "gui.conversation.send": gui.conversation_send,
    "gui.conversation.output": gui.conversation_output,
    "gui.summary": gui.summary,
    "gui.idea.add": gui.add_idea,
    "gui.trash": gui.trash_list,
    "gui.lifecycle": gui.lifecycle,
    "gui.repository.get": gui.repository_get,
    "gui.repository.action": gui.repository_action,
    "gui.integrations.get": gui.integrations_get,
    "gui.integrations.authorize": gui.integrations_authorize,
    "gui.integrations.reconcile": gui.integrations_reconcile,
    "gui.execute": gui.execute_tasks,
    "gui.run.action": gui.run_action,
    "gui.run.get": gui.run_get,
    "gui.runs": gui.runs,
    "gui.provider.configure": lambda provider, command: (
        providers.configure_provider(provider, command),
        {"providers": providers.show_providers()},
    )[1],
}


def _admit(method, params):
    protected = method.startswith(("project.", "projects.", "skill.", "continuity.")) or method in {
        "cleanup",
        "engine.status",
        "run.integrate",
        "gui.projects",
        "gui.atlas",
        "gui.create",
        "gui.open",
        "gui.import",
        "gui.summary",
        "gui.idea.add",
        "gui.trash",
        "gui.lifecycle",
        "gui.repository.get",
        "gui.repository.action",
        "gui.integrations.get",
        "gui.integrations.authorize",
        "gui.integrations.reconcile",
        "gui.execute",
        "gui.conversation.send",
    }
    protected = protected or method == "gui.conversation.open" and params.get("project") is not None
    protected = protected or method == "gui.run.action" and params.get("action") == "apply"
    if protected:
        provider_service.require_access()
    if method in {"skill.run", "gui.execute", "gui.conversation.send"}:
        provider = params.get("provider")
        provider_service.require_dispatch(
            provider if provider in {"codex", "claude", "gemini", "grok"} else None
        )


def invoke(method, params):
    if method not in OPERATIONS:
        raise KeyError(method)
    if not isinstance(params, dict):
        raise IntegrityError("Operation parameters must be an object.")
    operation = OPERATIONS[method]
    try:
        inspect.signature(operation).bind(**params)
    except TypeError as error:
        raise IntegrityError("Invalid operation parameters.") from error
    if "root" in params:
        if not isinstance(params["root"], str) or not params["root"] or len(params["root"]) > 4096:
            raise IntegrityError("Supply a bounded explicit project root.")
        params = {**params, "root": str(Path(params["root"]).absolute())}
    if method.startswith("gui."):
        try:
            _admit(method, params)
            return {"ok": True, "value": operation(**params)}
        except (IntegrityError, ValueError, OSError, RuntimeError) as error:
            return {"ok": False, "error": str(error)[:2048]}
    _admit(method, params)
    return operation(**params)
