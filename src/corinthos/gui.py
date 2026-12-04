# SPDX-License-Identifier: MPL-2.0
"""Bounded desktop interactions composed from the shared workspace/runtime."""

import ctypes
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from concurrent.futures import CancelledError
from pathlib import Path

from corinthos import providers, runtime, workspace
from corinthos.errors import ConflictError, IntegrityError
from corinthos.filesystem import atomic_json, file_lock, plain_path, read_json
from corinthos.user_state import state_root

_ID = re.compile(r"[a-f0-9]{32}")
_CLAIMS = ["repo", "context", "task", "task_agents", "context_agents", ".agents"]
_TERMINAL = {"SUCCEEDED", "FAILED", "CANCELLED", "INTERRUPTED"}


def _claims_for(root):
    return (
        ["repo", "context", "testing", "agents/work"]
        if workspace.open_project(root).get("managed")
        else _CLAIMS
    )


class Cancelled(Exception):
    pass


def _home():
    path = state_root() / "gui"
    plain_path(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _id(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise IntegrityError("Supply a valid GUI identifier.")
    return value


def _text(value, label, limit, *, empty=False):
    if (
        not isinstance(value, str)
        or (not empty and not value.strip())
        or "\0" in value
        or len(value.encode("utf-8")) > limit
    ):
        raise IntegrityError(f"{label} must be bounded UTF-8 text.")
    return value


def _name(value):
    value = _text(value, "Project name", 320)
    if (
        len(value) > 80
        or value != value.strip()
        or value.endswith(".")
        or any(c in '<>:"/\\|?*' or ord(c) < 32 for c in value)
        or value in {".", ".."}
        or value.split(".")[0].upper()
        in {
            "CON",
            "PRN",
            "AUX",
            "NUL",
            *[f"COM{i}" for i in range(1, 10)],
            *[f"LPT{i}" for i in range(1, 10)],
        }
    ):
        raise IntegrityError(
            "Use a plain project name without reserved filenames or path characters."
        )
    return value


def projects_base():
    override = os.environ.get("CORINTHOS_PROJECTS_DIR")
    if override:
        return workspace._root(override)
    if os.name == "nt":
        folder = (ctypes.c_byte * 16).from_buffer_copy(
            uuid.UUID("FDD39AD0-238F-46AF-ADB4-6C85480369C7").bytes_le
        )
        result = ctypes.c_wchar_p()
        call = ctypes.windll.shell32.SHGetKnownFolderPath
        call.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_wchar_p),
        ]
        if call(ctypes.byref(folder), 0, None, ctypes.byref(result)) != 0:
            raise IntegrityError("The Documents folder could not be located.")
        try:
            documents = Path(result.value)
        finally:
            ctypes.windll.ole32.CoTaskMemFree(result)
    else:
        documents = Path.home() / "Documents"
    return workspace._root(documents / "Corinthos Projects")


def project_ref(root):
    identity = workspace.open_project(root)
    if identity.get("managed"):
        if identity.get("status") == "importing":
            try:
                with file_lock(
                    Path(identity["root"]) / "agents/state/project.lock", blocking=False
                ):
                    identity = {
                        **identity,
                        "status": "failed",
                        "import_error": "The previous import was interrupted. Retry to recover its retained state.",
                    }
            except ConflictError:
                pass
        return {**identity, "import_source": None}
    value = read_json(Path(identity["root"]) / "context_agents/corinthos/state.json")
    name = _text(value.get("name", Path(identity["root"]).name), "Project name", 320)
    description = _text(value.get("description", ""), "Project description", 4000, empty=True)
    source = value.get("import_source")
    if source is not None:
        _text(source, "Import source", 16384)
    return {**identity, "name": name, "description": description, "import_source": source}


def _project(value):
    if not isinstance(value, dict) or not isinstance(value.get("root"), str):
        raise IntegrityError("Select a project workspace.")
    current = project_ref(value["root"])
    if current["project_id"] != value.get("project_id"):
        raise ConflictError("This request belongs to a different project.")
    return current


def _remember(project):
    from corinthos.application.service import _remember as remember

    return remember(project)


def projects():
    from corinthos.application.service import projects_list

    entries = []
    for row in projects_list()["projects"]:
        try:
            entries.append({**project_ref(row["root"]), "available": True})
        except (KeyError, OSError, ValueError, IntegrityError, ConflictError):
            entries.append(
                {
                    "root": str(row.get("root", ""))[:4096],
                    "name": str(row.get("name", "Unavailable project"))[:80],
                    "available": False,
                }
            )
        if len(entries) >= 10:
            break
    from corinthos.projects import ProjectCatalog

    result = {"projects": entries, "base": str(ProjectCatalog().directory)}
    while len(json.dumps(result).encode()) > 48000 and entries:
        entries.pop()
    return result


def atlas(cursor=0, revision=None):
    from corinthos.projects import ProjectCatalog

    if type(cursor) is not int or cursor < 0:
        raise IntegrityError("Select a valid Atlas page cursor.")
    snapshot = ProjectCatalog().atlas()
    total = len(snapshot["projects"])
    current_revision = hashlib.sha256(
        json.dumps(
            {
                "projects": [
                    (project["project_id"], project["atlas_slot"])
                    for project in snapshot["projects"]
                ],
                "reserved_slots": snapshot["reserved_slots"],
            },
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    entries = []
    result = {
        **snapshot,
        "projects": entries,
        "next_cursor": None,
        "total": total,
        "revision": current_revision,
    }
    if (cursor > 0 or revision is not None) and revision != current_revision:
        return {**result, "changed": True}
    if cursor > total:
        raise IntegrityError("Select a valid Atlas page cursor.")
    for index, row in enumerate(snapshot["projects"][cursor:], start=cursor):
        try:
            value = {**project_ref(row["root"]), "available": True}
            if value["project_id"] != row["project_id"]:
                raise ConflictError("The Atlas project identity has changed.")
        except (
            KeyError,
            OSError,
            ValueError,
            sqlite3.DatabaseError,
            IntegrityError,
            ConflictError,
        ):
            value = {
                "project_id": row["project_id"],
                "root": row["root"],
                "name": row.get("name", "Unavailable project"),
                "description": "",
                "workspace_format": row.get("workspace_format", 1),
                "status": "unavailable",
                "available": False,
            }
        description = value.get("description", "")
        entries.append(
            {
                **value,
                "description": description[:512],
                "description_truncated": len(description) > 512,
                "atlas_slot": row["atlas_slot"],
            }
        )
        result["next_cursor"] = index + 1 if index + 1 < total else None
        if len(json.dumps(result).encode()) > 48000:
            entries.pop()
            if not entries:
                raise IntegrityError("This project's metadata exceeds the Atlas page limit.")
            result["next_cursor"] = index
            break
    return result


def _op_path(identity):
    return _home() / "operations" / (_id(identity) + ".json")


def _valid_progress(value):
    percentage = value.get("progress_percent")
    return "progress_percent" not in value or (
        type(percentage) is int
        and 0 <= percentage <= 100
        and (percentage < 100 or value.get("status") == "SUCCEEDED")
    )


def _read_op(identity, *, locked=False):
    if not locked:
        with file_lock(_op_path(identity).with_suffix(".lock")):
            return _read_op(identity, locked=True)
    value = read_json(_op_path(identity))
    if (
        not isinstance(value, dict)
        or value.get("operation_id") != identity
        or value.get("status") not in runtime.ACTIVE | _TERMINAL
        or not _valid_progress(value)
    ):
        raise IntegrityError("GUI operation is missing or invalid.")
    return value


def _change_op(identity, *, check_cancel=False, **changes):
    path = _op_path(identity)
    with file_lock(path.with_suffix(".lock")):
        value = _read_op(identity, locked=True)
        if check_cancel and value.get("cancel_requested"):
            raise Cancelled()
        previous_progress = value.get("progress_percent", 0)
        value.update(changes, updated_at=time.time())
        if not _valid_progress(value):
            raise IntegrityError("GUI operation progress is invalid.")
        if "progress_percent" in changes:
            value["progress_percent"] = max(previous_progress, value["progress_percent"])
        atomic_json(path, value)
    return value


def _view_op(value):
    result = {
        key: value.get(key)
        for key in (
            "operation_id",
            "kind",
            "status",
            "phase",
            "project",
            "message",
            "error",
            "cancel_requested",
        )
    }
    run = value.get("run")
    result["run"] = (
        {key: run[key] for key in ("run_id", "project_id", "engine") if key in run} if run else None
    )
    result["result"] = {
        key: item for key, item in value.get("result", {}).items() if key not in {"project", "run"}
    }
    if "progress_percent" in value:
        result["progress_percent"] = value["progress_percent"]
    if value["kind"] == "integration":
        if result.get("project"):
            project = dict(result["project"])
            description = project.get("description", "").encode("utf-8")
            if len(description) > 512:
                project.update(
                    description=description[:512].decode("utf-8", errors="ignore"),
                    description_truncated=True,
                )
            result["project"] = project
        integration = result["result"].get("integration")
        if isinstance(integration, dict):
            groups = list(integration.get("groups", []))
            integration = {**integration, "groups": groups}
            result["result"]["integration"] = integration
            while len(json.dumps(result).encode()) > 48_000 and groups:
                groups.pop()
                integration["details_truncated"] = True
        if len(json.dumps(result).encode()) > 48_000:
            raise IntegrityError("Integration status exceeds the supported transport budget.")
    return result


def _launch_operation(identity):
    runtime._register(_home(), identity)
    flags = (
        {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
        if os.name == "nt"
        else {"start_new_session": True}
    )
    subprocess.Popen(
        [sys.executable, "-B", "-m", "corinthos.gui_worker", identity],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        **flags,
    )


def _start(kind, payload, *, project=None):
    if kind in {"create", "import", "conversation", "execute"}:
        from corinthos.provider_service import require_access, require_dispatch
        from corinthos.provider_settings import PROVIDERS

        require_access()
        provider = payload.get("provider")
        if provider in PROVIDERS:
            from corinthos.native_provider import NativeProvider

            require_dispatch(provider)
            payload = {
                **payload,
                "native_context": NativeProvider.capture(provider, "Medium")
                if kind == "conversation"
                else NativeProvider(provider).capture_data,
            }
        elif provider:
            payload = {**payload, "provider_binding": require_dispatch()}
    with file_lock(_home() / "dispatch.lock"):
        paths = (
            sorted((_home() / "operations").glob("*.json"), key=lambda p: p.stat().st_mtime)
            if (_home() / "operations").exists()
            else []
        )
        for path in paths:
            item = _read_op(path.stem)
            if (
                kind == "execute"
                and item["kind"] == kind
                and item.get("project", {}).get("project_id") == project["project_id"]
                and item["status"] in runtime.ACTIVE
            ):
                if set(item.get("payload", {}).get("group_ids") or []) != set(
                    payload.get("group_ids") or []
                ):
                    raise ConflictError(
                        "A different selected-group run is active; wait or cancel it before starting another."
                    )
                return _view_op(item)
        if len(paths) >= 128:
            for path in paths:
                item = _read_op(path.stem)
                if item["status"] in _TERMINAL and not item.get("stage"):
                    path.unlink()
                    paths.remove(path)
                    break
            if len(paths) >= 128:
                raise ConflictError(
                    "GUI operation history is full; recover pending operations first."
                )
        identity = uuid.uuid4().hex
        now = time.time()
        value = {
            "operation_id": identity,
            "run_id": identity,
            "kind": kind,
            "payload": payload,
            "project": project,
            "status": "STARTING",
            "phase": "Queued",
            "created_at": now,
            "updated_at": now,
            "cancel_requested": False,
        }
        if kind == "import":
            value["progress_percent"] = 0
        if kind == "action":
            value["run"] = {
                "root": project["root"],
                "project_id": project["project_id"],
                "run_id": payload["run_id"],
            }
        atomic_json(_op_path(identity), value)
        try:
            _launch_operation(identity)
        except (OSError, IntegrityError) as error:
            _change_op(identity, status="FAILED", error=str(error)[:2048])
            raise
    return _view_op(value)


def operation_get(operation_id):
    value = _read_op(_id(operation_id))
    if value["status"] in runtime.ACTIVE and not runtime._alive(_home(), value):
        # Completion can race the ownership probe; never replace a terminal result.
        value = _read_op(operation_id)
        if value["status"] not in runtime.ACTIVE or runtime._alive(_home(), value):
            _reconcile_conversation_operation(value)
            return _view_op(value)
        # Only a matching newly owned publication can be recovered automatically.
        final = value.get("final")
        if value.get("phase") == "Publishing" and final:
            try:
                expected = projects_base() / _name(value["payload"]["name"])
                stage = projects_base() / (".corinthos-stage-" + operation_id)
                if str(expected) != final or value.get("stage") not in {None, str(stage)}:
                    raise IntegrityError("Publication journal has an unexpected path.")
                if stage.exists():
                    marker = stage / "context_agents/corinthos/state.json"
                    stored = read_json(marker)
                    owner = read_json(stage / "context_agents/corinthos/gui-owner.json")
                    if (
                        owner
                        != {"operation_id": operation_id, "project_id": value.get("stage_uuid")}
                        or stored.get("project_id") != value.get("stage_uuid")
                        or stored.get("root") not in {str(stage), final}
                    ):
                        raise IntegrityError(
                            "Publication staging ownership could not be confirmed."
                        )
                    stored["root"] = str(stage)
                    atomic_json(marker, stored)
                project = project_ref(final)
                owner_path = Path(final) / "context_agents/corinthos/gui-owner.json"
                owner = read_json(owner_path)
                owned = owner == {
                    "operation_id": operation_id,
                    "project_id": value.get("stage_uuid"),
                } or (
                    value.get("stage") is None
                    and value.get("project", {}).get("project_id") == project["project_id"]
                )
                if (
                    project["project_id"] == value.get("stage_uuid")
                    and owned
                    and not read_json(Path(final) / "context_agents/corinthos/runs.json", {})
                ):
                    owner_path.unlink(missing_ok=True)
                    value = _change_op(
                        operation_id,
                        status="SUCCEEDED",
                        project=_remember(project),
                        stage=None,
                        message="Project publication recovered.",
                    )
            except (OSError, IntegrityError, ConflictError):
                pass
        if value["status"] in runtime.ACTIVE:
            with file_lock(_op_path(operation_id).with_suffix(".lock")):
                value = _read_op(operation_id, locked=True)
                if value["status"] in runtime.ACTIVE and not runtime._alive(_home(), value):
                    value.update(
                        status="INTERRUPTED",
                        error="The operation worker exited. Owned staging and isolated outputs were preserved.",
                    )
                    atomic_json(_op_path(operation_id), value)
    _reconcile_conversation_operation(value)
    return _view_op(value)


def operation_cancel(operation_id):
    path = _op_path(_id(operation_id))
    with file_lock(path.with_suffix(".lock")):
        value = _read_op(operation_id, locked=True)
        if value["status"] in runtime.ACTIVE:
            if value.get("phase") == "Publishing" or (
                value["kind"] == "import" and value.get("progress_percent", 0) >= 90
            ):
                raise ConflictError("Publication is committing; wait for its actual result.")
            value.update(
                cancel_requested=True,
                message="Cancellation requested; waiting for owned work to stop.",
            )
            atomic_json(path, value)
    return _view_op(value)


def create(
    name, description, provider=None, repository=None, atlas_slot=None, repository_mode=None
):
    from corinthos.projects import ProjectCatalog

    name = _name(name)
    description = _text(description, "Project description", 4000, empty=True)
    atlas_slot = ProjectCatalog._atlas_slot(atlas_slot)
    return _start(
        "create",
        {
            "name": name,
            "description": description,
            "repository": repository,
            "atlas_slot": atlas_slot,
            "repository_mode": repository_mode,
        },
    )


def _containing(path):
    path = workspace._root(path)
    if not path.is_dir():
        raise IntegrityError("Select an existing project directory.")
    for candidate in (path, *list(path.parents)[:24]):
        from corinthos.projects import is_managed

        if is_managed(candidate):
            return project_ref(candidate)
        marker = candidate / "context_agents/corinthos/state.json"
        if marker.exists():
            if (candidate / "context_agents/corinthos/gui-owner.json").exists():
                raise ConflictError(
                    "This owned project creation/import has not finished publication."
                )
            return project_ref(candidate)
        if all((candidate / name).is_dir() for name in ("repo", "context", "task")):
            workspace.initialize(candidate)
            return project_ref(candidate)
    from corinthos.projects import ProjectCatalog

    candidates = [
        project
        for project in ProjectCatalog().list()
        if project.get("repository")
        and (Path(project["repository"]) == path or Path(project["repository"]) in path.parents)
    ]
    if candidates:
        selected = max(candidates, key=lambda project: len(Path(project["repository"]).parts))
        return project_ref(selected["root"])
    return None


def _catalog_project(value, *, include_trashed=False):
    from corinthos.projects import ProjectCatalog

    if not isinstance(value, dict) or not isinstance(value.get("root"), str):
        raise IntegrityError("Select a managed project.")
    catalog = ProjectCatalog()
    project = catalog.get(value.get("project_id"), include_trashed=include_trashed)
    if workspace._root(value["root"]) != Path(project["root"]):
        raise ConflictError("This request belongs to a different project.")
    return catalog, project


def trash_list(cursor=0, revision=None):
    from corinthos.projects import ProjectCatalog

    if type(cursor) is not int or not 0 <= cursor <= 1_000_000:
        raise IntegrityError("Supply a bounded Trash cursor.")
    rows = ProjectCatalog().trashed()
    current = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    result = {
        "projects": [],
        "total": len(rows),
        "next_cursor": None,
        "revision": current,
        "changed": bool(revision and revision != current),
    }
    if result["changed"]:
        return result
    for index, row in enumerate(rows[cursor : cursor + 100], cursor):
        result["projects"].append({**row, "description": row.get("description", "")[:512]})
        if len(json.dumps(result).encode()) > 48000:
            result["projects"].pop()
            if not result["projects"]:
                raise IntegrityError("This Trash entry exceeds the supported page size.")
            result["next_cursor"] = index
            break
        result["next_cursor"] = index + 1 if index + 1 < len(rows) else None
    return result


def lifecycle(project, action, strategy="maintain", repository=None, atlas_slot=None):
    from corinthos.projects import ProjectCatalog

    if action not in {"trash", "inspect", "restore", "purge"}:
        raise IntegrityError("Select a supported project lifecycle action.")
    _, selected = _catalog_project(project, include_trashed=True)
    if strategy not in {"maintain", "update"}:
        raise IntegrityError("Choose Maintain Local Version or Update Local Version.")
    if repository is not None:
        repository = str(workspace._root(repository))
    return _start(
        "lifecycle",
        {
            "action": action,
            "strategy": strategy,
            "repository": repository,
            "atlas_slot": ProjectCatalog._atlas_slot(atlas_slot),
        },
        project=selected,
    )


def repository_get(project):
    from corinthos.repositories import repository_snapshot

    _, selected = _catalog_project(project)
    return repository_snapshot(selected["root"])


def repository_action(project, action, mode=None, repository=None):
    from corinthos.repositories import MODES

    _, selected = _catalog_project(project)
    if action not in {"configure", "verify", "connect"} or (mode is not None and mode not in MODES):
        raise IntegrityError("Select a supported repository action and mode.")
    if repository is not None:
        repository = str(workspace._root(repository))
    return _start(
        "repository", {"action": action, "mode": mode, "repository": repository}, project=selected
    )


def integrations_get(project, cursor=0):
    from corinthos.engine.api import integrations

    _, selected = _catalog_project(project)
    return integrations(selected["root"], cursor=cursor)


def integrations_authorize(project, candidate_ids):
    _, selected = _catalog_project(project)
    if (
        not isinstance(candidate_ids, list)
        or not 1 <= len(candidate_ids) <= 100
        or any(not isinstance(item, str) or not item or len(item) > 160 for item in candidate_ids)
        or len(set(candidate_ids)) != len(candidate_ids)
    ):
        raise IntegrityError("Select a bounded list of tested integration candidates.")
    return _start("integration", {"candidate_ids": candidate_ids}, project=selected)


def integrations_reconcile(project, candidate_ids=None):
    _, selected = _catalog_project(project)
    if candidate_ids is not None and (
        not isinstance(candidate_ids, list)
        or not 1 <= len(candidate_ids) <= 100
        or any(not isinstance(item, str) or not item or len(item) > 160 for item in candidate_ids)
        or len(set(candidate_ids)) != len(candidate_ids)
    ):
        raise IntegrityError("Select a bounded list of retained integration candidates.")
    return _start(
        "integration", {"action": "reconcile", "candidate_ids": candidate_ids}, project=selected
    )


def _management_work(identity, op):
    from corinthos import repositories

    payload = op["payload"]
    catalog, project = _catalog_project(op["project"], include_trashed=op["kind"] == "lifecycle")

    def cancelled():
        return bool(_read_op(identity).get("cancel_requested"))

    def phase(text):
        return _change_op(identity, phase=text)

    if op["kind"] == "lifecycle":
        action, project_id = payload["action"], project["project_id"]
        phase(
            {
                "trash": "Moving project to Trash",
                "inspect": "Checking retained repository",
                "restore": "Restoring project",
                "purge": "Permanently deleting managed project",
            }[action]
        )
        if action == "inspect":
            check = catalog.inspect_restore(
                project_id, payload.get("repository"), cancelled=cancelled
            )
            return {"project": None, "action": action, "inspection": check}
        if action == "restore":
            result = catalog.restore(
                project_id,
                payload["strategy"],
                payload.get("repository"),
                payload.get("atlas_slot"),
                cancelled=cancelled,
                phase=phase,
                exclude_operation=identity,
            )
            if result["analysis_incomplete"]:
                result["retained_project"] = result.pop("project")
                result["project"] = None
            else:
                result["project"] = _remember(project_ref(result["project"]["root"]))
            return {**result, "action": action, "project_id": project_id}
        result = (catalog.trash if action == "trash" else catalog.purge)(
            project_id, exclude_operation=identity
        )
        return {**result, "project": None, "action": action, "project_id": project_id}
    if op["kind"] == "repository":
        action = payload["action"]
        phase("Connecting GitHub" if action == "connect" else "Checking repository configuration")
        if action == "configure":
            from corinthos.engine.store import EngineStore
            from corinthos.lifecycle import _busy

            store = EngineStore(project["root"])
            mode = payload.get("mode")
            if (mode == "no_repo") != (store.source_kind == "managed-local"):
                raise ConflictError(
                    "Changing source kinds requires an explicit source migration; import a separate project to preserve existing code."
                )
            with (
                file_lock(store.base / "project.lock", blocking=False),
                file_lock(store.base / "run.lock", blocking=False),
            ):
                _busy(project, identity)
                result = repositories.configure_repository(
                    project["root"], mode, payload.get("repository"), locked=True
                )
        elif action == "connect":
            result = repositories.connect_github(
                project["root"],
                cancelled=cancelled,
                observer=lambda value: _change_op(
                    identity, phase=value.get("message", "Complete GitHub sign-in"), result=value
                ),
            )
        else:
            result = repositories.verify_github(project["root"], cancelled=cancelled)
        return {"repository": result, "message": "Repository configuration refreshed."}
    reconcile = payload.get("action") == "reconcile"
    phase(
        "Checking GitHub merge outcomes"
        if reconcile
        else "Revalidating authorized integration candidates"
    )
    if reconcile:
        from corinthos.engine.api import reconcile_integrations as action
    else:
        from corinthos.engine.api import authorize_integrations as action
    result = action(project["root"], payload["candidate_ids"], cancelled=cancelled)
    return {
        "integration": result,
        "message": "GitHub integration result: " + result["status"] + ".",
    }


def open_selected(path):
    project = _containing(path)
    if project is None:
        raise IntegrityError(
            "No Corinthos workspace contains this folder. Use Import Project for an unmanaged source."
        )
    return _remember(project)


def import_selected(
    path,
    description="",
    provider=None,
    action=None,
    project=None,
    atlas_slot=None,
    repository_mode=None,
):
    from corinthos.projects import ProjectCatalog

    description = _text(description, "Project description", 4000, empty=True)
    atlas_slot = ProjectCatalog._atlas_slot(atlas_slot)
    if action is not None:
        if action not in {"retry", "discard"}:
            raise IntegrityError("Select Retry or Discard for an incomplete import.")
        selected = _project(project)
        if not selected.get("managed") or selected["root"] != str(workspace._root(path)):
            raise ConflictError("Import recovery belongs to another project.")
        return {
            "operation": _start(
                "import", {"action": action, "provider": provider}, project=selected
            )
        }
    selected = _containing(path)
    if selected is not None:
        if not selected.get("managed") or Path(path).is_relative_to(Path(selected["root"])):
            return {"project": _remember(selected)}
        source = Path(selected["repository"])
    else:
        source = workspace._root(path)
    workspace._legacy(source)
    name = _name(selected["name"] if selected else source.name)
    return {
        "operation": _start(
            "import",
            {
                "source": str(source),
                "name": name,
                "description": description,
                "provider": provider,
                "atlas_slot": atlas_slot,
                "repository_mode": repository_mode,
            },
            project=selected,
        )
    }


def _check_cancel(identity):
    if _read_op(identity).get("cancel_requested"):
        raise Cancelled()


def _wait_run(identity, root, run_id):
    _change_op(
        identity,
        run={
            "root": str(root),
            "project_id": workspace.open_project(root)["project_id"],
            "run_id": run_id,
        },
    )
    while True:
        if _read_op(identity).get("cancel_requested"):
            runtime.cancel(root, run_id)
        run = runtime.get(root, run_id)
        if run["status"] not in runtime.ACTIVE and not runtime._alive(root, run):
            break
        time.sleep(0.1)
    _check_cancel(identity)
    if run["status"] != "SUCCEEDED":
        if run["status"] == "CANCELLED":
            raise Cancelled()
        raise ConflictError(run.get("error") or f"Provider run ended with {run['status']}.")
    return run


def _metadata(root, name, description, source=None):
    root = Path(root)
    marker = root / "context_agents/corinthos/state.json"
    value = read_json(marker)
    value.update(name=name, description=description)
    if source:
        value["import_source"] = source
    atomic_json(marker, value)
    context = root / "context/PROJECT.md"
    plain_path(context, file=True)
    existing = context.read_text(encoding="utf-8-sig") if context.exists() else ""
    details = f"# {name}\n\n{description}\n"
    if details.strip() not in existing:
        context.write_text(details + ("\n" + existing if existing else ""), encoding="utf-8")


def _rename_new(source, destination):
    if os.name == "nt":
        os.rename(source, destination)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, "renameat2", None)
    if rename is None:
        raise IntegrityError(
            "This platform cannot safely publish without replacing an existing directory."
        )
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    if rename(-100, os.fsencode(source), -100, os.fsencode(destination), 1) != 0:
        raise OSError(
            ctypes.get_errno(), "Project destination could not be published without replacement."
        )


def _stage(identity):
    base = projects_base()
    base.mkdir(parents=True, exist_ok=True)
    stage = base / (".corinthos-stage-" + identity)
    stage.mkdir()
    _change_op(identity, stage=str(stage))
    project = workspace.initialize(stage)
    atomic_json(
        stage / "context_agents/corinthos/gui-owner.json",
        {"operation_id": identity, "project_id": project["project_id"]},
    )
    _change_op(identity, stage=str(stage), stage_uuid=project["project_id"])
    return stage


def _publish(identity, stage, name):
    _check_cancel(identity)
    target = projects_base() / name
    with file_lock(projects_base() / ".corinthos-publication.lock"):
        if os.path.lexists(target):
            raise ConflictError(
                "The destination was created by another operation; no files were replaced."
            )
        value = read_json(stage / "context_agents/corinthos/state.json")
        op = _read_op(identity)
        if value["project_id"] != op["stage_uuid"] or read_json(
            stage / "context_agents/corinthos/runs.json", {}
        ):
            raise ConflictError("Owned staging still has runtime records or a different identity.")
        with file_lock(_op_path(identity).with_suffix(".lock")):
            op = _read_op(identity, locked=True)
            if op.get("cancel_requested"):
                raise Cancelled()
            op.update(phase="Publishing", final=str(target))
            atomic_json(_op_path(identity), op)
        value["root"] = str(target)
        atomic_json(stage / "context_agents/corinthos/state.json", value)
        try:
            _rename_new(stage, target)
        except BaseException:
            value["root"] = str(stage)
            atomic_json(stage / "context_agents/corinthos/state.json", value)
            raise
        project = project_ref(target)
        (target / "context_agents/corinthos/gui-owner.json").unlink()
        _change_op(identity, stage=None, project=project, run=None)
        return _remember(project)


def _remove_stage(identity):
    op = _read_op(identity)
    if not op.get("stage"):
        return
    stage = Path(op["stage"])
    if stage != projects_base() / (".corinthos-stage-" + identity) or not stage.exists():
        return
    owner = read_json(stage / "context_agents/corinthos/gui-owner.json")
    if owner != {"operation_id": identity, "project_id": op.get("stage_uuid")}:
        raise ConflictError("Owned staging could not be confirmed; it was preserved.")
    for path in stage.rglob("*"):
        plain_path(path, file=not path.is_dir())
    shutil.rmtree(stage)
    _change_op(identity, stage=None)


def _copy_source(source, stage):
    if source == projects_base() or source in projects_base().parents:
        raise ConflictError("Import source cannot contain the managed project destination.")
    before = runtime._files(source)
    for relative, digest in before.items():
        origin, destination = source / relative, stage / "repo" / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origin, destination)
        if runtime.hashlib.sha256(destination.read_bytes()).hexdigest() != digest:
            raise ConflictError("Source changed during import; no workspace was published.")
    if runtime._files(source) != before:
        raise ConflictError("Source changed during import; no workspace was published.")
    for relative in before:
        first = relative.split("/")[0]
        if first in {
            "README.md",
            "AGENTS.md",
            "CLAUDE.md",
            ".agents",
            "context",
            "context_agents",
            "task",
            "task_agents",
        }:
            destination = stage / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / relative, destination)


def _creation_work(identity, op):
    from corinthos.analysis import analyze_project
    from corinthos.projects import ProjectCatalog
    from corinthos.user_state import update_state

    payload = op["payload"]
    _check_cancel(identity)
    selected = _project(op["project"]) if op.get("project") else None
    catalog = ProjectCatalog(selected["catalog_home"] if selected else None)
    action = payload.get("action")
    if action == "discard":
        result = catalog.discard_import(selected["project_id"])

        def forget(value):
            value["projects"] = [
                row
                for row in value.get("projects", [])
                if row.get("project_id") != selected["project_id"]
            ]
            return value

        update_state("recent-projects.json", {"version": 1, "projects": []}, forget)
        return {
            "project": None,
            "message": "Incomplete import discarded; external source preserved.",
            **result,
        }
    if op["kind"] == "create":
        _change_op(identity, phase="Creating project")
        value = catalog.create(
            payload["name"],
            payload["description"],
            payload.get("repository"),
            atlas_slot=payload.get("atlas_slot"),
            repository_mode=payload.get("repository_mode"),
        )
    else:

        def progress(text, percentage):
            _change_op(
                identity,
                check_cancel=percentage < 95,
                phase=text,
                progress_percent=percentage,
            )

        def analyzer(project):
            _change_op(identity, project=project_ref(project["root"]), phase="Analyzing project")
            return analyze_project(
                project,
                payload.get("provider"),
                cancelled=lambda: bool(_read_op(identity).get("cancel_requested")),
                native_context=payload.get("native_context"),
                provider_binding=payload.get("provider_binding"),
                progress=progress,
            )

        progress("Importing project", 5)
        value = (
            catalog.retry_import(selected["project_id"], analyzer, progress=progress)
            if action == "retry"
            else catalog.import_project(
                payload["source"],
                payload["name"],
                payload.get("description", ""),
                analyzer,
                atlas_slot=payload.get("atlas_slot"),
                repository_mode=payload.get("repository_mode"),
                progress=progress,
            )
        )
    project = _remember(project_ref(value["root"]))
    _change_op(identity, project=project)
    _check_cancel(identity)
    if value.get("import_error"):
        raise ConflictError(
            value["import_error"] + " The incomplete import was retained for Retry or Discard."
        )
    _check_cancel(identity)
    return {
        "project": project,
        "message": "Project created."
        if op["kind"] == "create"
        else "Project imported; its external repository remains at the selected path.",
    }


def _conversation_path(identity):
    return _home() / "conversations" / (_id(identity) + ".json")


def _read_conversation(identity, *, locked=False):
    if not locked:
        with file_lock(_conversation_path(identity).with_suffix(".lock")):
            return _read_conversation(identity, locked=True)
    value = read_json(_conversation_path(identity))
    if (
        not isinstance(value, dict)
        or value.get("conversation_id") != identity
        or value.get("kind") not in {"main", "project"}
    ):
        raise IntegrityError("Conversation is missing or invalid.")
    if value["kind"] == "project":
        project = _project(value["project"])
        if value.get("root") != project["root"]:
            raise IntegrityError("Conversation root differs from its project identity.")
    elif value["root"] != str(_home() / "main-workspace"):
        raise IntegrityError("Main conversation cannot target a project.")
    return value


def _conversation_view(value):
    messages = []
    for message in reversed(value.get("messages", [])):
        candidate = {**message, "text": message.get("text", "")[:4096]}
        if len(json.dumps([candidate, *messages]).encode()) > 40000:
            break
        messages.insert(0, candidate)
    result = {
        "conversation_id": value["conversation_id"],
        "kind": value["kind"],
        "project": value.get("project"),
        "messages": messages,
    }
    while len(json.dumps(result).encode()) > 48000 and messages:
        messages.pop(0)
    return {**result, "omitted": len(value.get("messages", [])) - len(messages)}


def conversation_open(project=None):
    project = _project(project) if project is not None else None
    key = project["project_id"] if project else "main"
    with file_lock(_home() / "conversations.lock"):
        index = read_json(_home() / "conversations.json", {})
        if key not in index:
            if len(index) >= 64:
                raise ConflictError(
                    "Conversation registry is full; retain existing project conversations first."
                )
            identity = uuid.uuid4().hex
            root = project["root"] if project else str(_home() / "main-workspace")
            if project is None:
                workspace.initialize(root)
            value = {
                "conversation_id": identity,
                "kind": "project" if project else "main",
                "project": project,
                "root": root,
                "messages": [],
            }
            atomic_json(_conversation_path(identity), value)
            index[key] = identity
            atomic_json(_home() / "conversations.json", index)
        return conversation_get(index[key])


def conversation_get(conversation_id):
    value = _read_conversation(_id(conversation_id))
    for message in value["messages"]:
        if message.get("status") in runtime.ACTIVE and message.get("operation_id"):
            operation_get(message["operation_id"])
    return _conversation_view(_read_conversation(conversation_id))


def _save_conversation(path, value):
    while len(json.dumps(value).encode()) > 220000 and len(value["messages"]) > 2:
        if value["messages"][0].get("status") in runtime.ACTIVE:
            raise ConflictError("Active conversation context cannot be discarded.")
        value["messages"].pop(0)
    atomic_json(path, value)


def conversation_send(conversation_id, message, provider):
    message = _text(message, "Message", 8192)
    providers.command_for(provider)
    conversation_get(conversation_id)
    path = _conversation_path(conversation_id)
    with file_lock(path.with_suffix(".lock")):
        value = _read_conversation(conversation_id, locked=True)
        if any(item.get("status") in runtime.ACTIVE for item in value["messages"]):
            raise ConflictError("Wait for or cancel this conversation's active request.")
        operation = _start(
            "conversation",
            {"conversation_id": conversation_id, "message": message, "provider": provider},
            project=value.get("project"),
        )
        value["messages"] = value["messages"][-20:]
        value["messages"].extend(
            [
                {"role": "user", "text": message},
                {
                    "role": "assistant",
                    "text": "",
                    "operation_id": operation["operation_id"],
                    "status": "STARTING",
                },
            ]
        )
        _save_conversation(path, value)
    return operation


def _update_message(conversation_id, operation_id, **changes):
    path = _conversation_path(conversation_id)
    with file_lock(path.with_suffix(".lock")):
        value = _read_conversation(conversation_id, locked=True)
        for message in value["messages"]:
            if message.get("operation_id") == operation_id:
                message.update(changes)
        _save_conversation(path, value)


def _reconcile_conversation_operation(operation):
    if operation["kind"] != "conversation" or operation["status"] not in _TERMINAL:
        return
    identity = operation["payload"]["conversation_id"]
    path = _conversation_path(identity)
    with file_lock(path.with_suffix(".lock"), blocking=False):
        value = _read_conversation(identity, locked=True)
        changed = False
        for message in value["messages"]:
            if (
                message.get("operation_id") == operation["operation_id"]
                and message.get("status") in runtime.ACTIVE
            ):
                # Coordinator recovery does not cancel/discard an admitted provider run.
                # Its immutable run/output association and existing text stay available.
                message.update(status=operation["status"], error=operation.get("error"))
                changed = True
        if changed:
            _save_conversation(path, value)


def conversation_output(conversation_id, run_id, cursor=0):
    value = _read_conversation(conversation_id)
    if not any(message.get("run_id") == run_id for message in value["messages"]):
        raise ConflictError("That run belongs to a different conversation.")
    try:
        return runtime.output(value["root"], run_id, cursor, blocking=False)
    except ConflictError as error:
        raise ConflictError(
            "Project is busy. Retry output shortly; the output cursor is unchanged."
        ) from error


def _conversation_work(identity, op):
    from corinthos.gui_content import project_context

    value = _read_conversation(op["payload"]["conversation_id"])
    history = (
        "\n".join(
            f"{message['role']}: {message.get('text', '')}"
            for message in value["messages"][-12:]
            if message.get("text")
        )
        .encode("utf-8")[-20000:]
        .decode("utf-8", errors="replace")
    )
    context = (
        project_context(value["root"])
        if value["kind"] == "project"
        else "This is the Main conversation. No project is selected. Give general guidance; do not perform project work, invoke project skills or use a remembered project."
    )
    prompt = f"You are the Corinthos conversation agent.\n{context}\n\nConversation:\n{history}\n\nUser: {op['payload']['message']}\nRespond directly in readable text. Use the isolated workspace for project work; applying changes to the canonical project is a separate explicit user action."
    native_context = op["payload"].get("native_context")
    binding = (
        native_context["binding"]
        if native_context is not None
        else op["payload"].get("provider_binding")
    )
    if binding is not None:
        from corinthos.provider_service import ensure_dispatch

        ensure_dispatch(
            binding=binding,
            cancelled=lambda: bool(_read_op(identity).get("cancel_requested")),
        )
    run = runtime.start(
        value["root"],
        "conversation",
        provider=op["payload"]["provider"],
        prepared_prompt=prompt,
        claims=_claims_for(value["root"]) if value["kind"] == "project" else [],
        provider_context=native_context,
        provider_binding=op["payload"].get("provider_binding"),
    )
    _update_message(value["conversation_id"], identity, run_id=run["run_id"], status="RUNNING")
    try:
        run = _wait_run(identity, value["root"], run["run_id"])
    finally:
        run = runtime.get(value["root"], run["run_id"])
        output, cursor = "", 0
        while True:
            chunk = runtime.output(value["root"], run["run_id"], cursor)
            output += chunk["text"]
            if chunk["complete"] or chunk["cursor"] == cursor:
                break
            cursor = chunk["cursor"]
        _update_message(
            value["conversation_id"],
            identity,
            text=output[:8192],
            truncated=len(output) > 8192,
            status=run["status"],
            error=run.get("error"),
        )
    return {
        "run": {"project_id": run["project_id"], "root": run["root"], "run_id": run["run_id"]},
        "message": "Provider execution completed; project changes remain isolated until applied.",
    }


def summary(project, kind, cursor=0):
    from corinthos.gui_content import summary as read_summary

    return read_summary(_project(project)["root"], kind, cursor)


def add_idea(project, title, description=""):
    from corinthos.engine.store import EngineStore

    project = _project(project)
    if not project.get("managed"):
        raise IntegrityError("Add New Idea requires a managed project; import this project first.")
    title = _text(title, "Idea title", 160).strip()
    if not title:
        raise IntegrityError("Enter an idea title.")
    description = _text(description, "Idea description", 16000, empty=True)
    return EngineStore(project["root"]).add("idea", title=title, description=description)


def execute_tasks(project, provider, group_ids=None):
    from corinthos.gui_content import pending_groups

    project = _project(project)
    groups = pending_groups(project["root"])
    if not groups:
        return {
            "empty": True,
            "message": "Nothing Yet" if project.get("managed") else "No Tasks Yet",
        }
    if project.get("managed"):
        if (
            not isinstance(group_ids, list)
            or not group_ids
            or any(not isinstance(identity, str) for identity in group_ids)
            or len(group_ids) != len(set(group_ids))
        ):
            raise ValueError("Select one or more distinct implementation groups.")
        available = {row["id"] for row in groups}
        if any(identity not in available for identity in group_ids):
            raise ValueError("Selected implementation group is unavailable in this project.")
    elif group_ids is not None:
        available = {str(row["group"]) for row in groups}
        if (
            not isinstance(group_ids, list)
            or not group_ids
            or any(
                not isinstance(identity, str) or identity not in available for identity in group_ids
            )
        ):
            raise ValueError("Selected implementation group is unavailable in this project.")
    providers.command_for(provider)
    return {
        "empty": False,
        "operation": _start(
            "execute", {"provider": provider, "group_ids": group_ids}, project=project
        ),
    }


def run_action(project, run_id, action, summary=""):
    project = _project(project)
    if project.get("managed"):
        from corinthos.engine.store import EngineStore

        with EngineStore(project["root"]).connect() as db:
            engine = db.execute("SELECT id FROM engine_runs WHERE id=?", (run_id,)).fetchone()
        if engine:
            if action != "cancel":
                raise IntegrityError(
                    "Codemaster owns integration; engine histories remain retained."
                )
            return _start(
                "action", {"run_id": run_id, "action": action, "engine": True}, project=project
            )
    if action not in {"apply", "discard", "cancel"}:
        raise IntegrityError("Select Apply Changes, Discard or Cancel.")
    if action == "discard":
        _text(summary, "Discard summary", 2048)
    try:
        runtime.get(project["root"], _id(run_id), blocking=False)
    except ConflictError as error:
        raise ConflictError(
            "Project is busy. Retry this action shortly; it was not queued."
        ) from error
    return _start(
        "action", {"run_id": run_id, "action": action, "summary": summary}, project=project
    )


def run_get(project, run_id):
    project = _project(project)
    if project.get("managed"):
        from corinthos.engine.store import EngineStore

        store = EngineStore(project["root"])
        with store.connect() as db:
            engine = db.execute("SELECT * FROM engine_runs WHERE id=?", (run_id,)).fetchone()
            has_candidates = db.execute(
                "SELECT name FROM sqlite_master WHERE name='engine_integrations'"
            ).fetchone()
            candidates = (
                db.execute(
                    "SELECT status,evidence FROM engine_integrations WHERE run_id=?", (run_id,)
                ).fetchall()
                if has_candidates
                else []
            )
        if engine:
            status = {
                "running": "RUNNING",
                "cancel-requested": "RUNNING",
                "success": "SUCCEEDED",
                "cancelled": "CANCELLED",
                "interrupted": "INTERRUPTED",
            }.get(engine["status"], "FAILED")
            return {
                "run_id": run_id,
                "engine": True,
                "status": status,
                "archived": bool(candidates)
                and all(json.loads(row["evidence"]).get("archived") is True for row in candidates),
                "integrated": bool(candidates)
                and all(
                    row["status"]
                    in {"integrated", "already-integrated", "integrated_local", "merged_remotely"}
                    for row in candidates
                ),
                "output_tail": "Inspect the retained engine report for selected-group results.",
                "error": None,
            }
    value = runtime.get(project["root"], run_id, blocking=False)
    return {
        **{
            key: value.get(key)
            for key in ("run_id", "status", "integrated", "error", "output_tail", "archive_reason")
        },
        "archived": bool(value.get("archived")),
    }


def runs(project):
    project = _project(project)
    rows = [
        {
            **{
                key: value.get(key)
                for key in ("run_id", "skill", "status", "integrated", "error", "archive_reason")
            },
            "archived": bool(value.get("archived")),
        }
        for value in runtime.list_runs(project["root"], blocking=False)
        if value["skill"] in {"conversation", "orchestrator"}
    ]
    if project.get("managed"):
        from corinthos.engine.store import EngineStore

        with EngineStore(project["root"]).connect() as db:
            identities = [
                row[0]
                for row in db.execute(
                    "SELECT r.id FROM engine_runs r "
                    "WHERE COALESCE(json_extract(r.context,'$.purpose'),'execution') <> 'analysis' "
                    "AND NOT EXISTS (SELECT 1 FROM engine_requests q "
                    "WHERE q.run_id=r.id AND q.stage='analyze-project') "
                    "ORDER BY r.rowid DESC LIMIT 25"
                )
            ]
        rows.extend(
            {**run_get(project, identity), "skill": "codemaster"} for identity in identities
        )
    return {"runs": rows}


def _forget_conversation_run(project, run_id):
    index = read_json(_home() / "conversations.json", {})
    identity = index.get(project["project_id"])
    if not identity:
        return
    path = _conversation_path(identity)
    with file_lock(path.with_suffix(".lock")):
        value = _read_conversation(identity, locked=True)
        for message in value["messages"]:
            if message.get("run_id") == run_id:
                message.pop("run_id")
                message["discarded"] = True
        _save_conversation(path, value)


def _task_work(identity, op):
    from corinthos.gui_content import pending_groups

    project = _project(op["project"])
    if project.get("managed"):
        from corinthos.engine import api

        def started(run_id):
            _change_op(
                identity,
                phase="Executing selected groups",
                engine_run_id=run_id,
                run={
                    "root": project["root"],
                    "project_id": project["project_id"],
                    "run_id": run_id,
                    "engine": True,
                },
            )

        result = api.execute(
            project["root"],
            op["payload"]["group_ids"],
            op["payload"]["provider"],
            on_started=started,
            cancelled=lambda: bool(_read_op(identity).get("cancel_requested")),
            native_context=op["payload"].get("native_context"),
            provider_binding=op["payload"].get("provider_binding"),
        )
        _check_cancel(identity)
        if result["status"] not in {
            "success",
            "validated",
            "pr_pending",
            "awaiting_authorization",
            "awaiting_github_merge",
            "integrated_local",
            "merged_remotely",
        }:
            raise ConflictError(
                "Codemaster stopped before completing integration; retained engine reports describe the result."
            )
        return {
            "engine": True,
            "engine_run_id": result.get("run_id"),
            "message": {
                "success": "Selected groups completed through codemaster.",
                "integrated_local": "Selected groups integrated into local main in Repo Simulation.",
                "merged_remotely": "Authorized candidates merged and verified on GitHub.",
                "validated": "Selected groups validated; no integration was performed.",
                "pr_pending": "Group pull requests published; awaiting the repository maintainer.",
                "awaiting_authorization": "Tested candidates are waiting for your merge authorization in Repository settings.",
                "awaiting_github_merge": "GitHub accepted the merge request; waiting for its merge queue.",
            }[result["status"]],
            "status": result["status"],
        }
    if not pending_groups(project["root"]):
        return {"message": "No Tasks Yet"}
    existing = next(
        (
            run
            for run in runtime.list_runs(project["root"])
            if run["skill"] == "orchestrator" and run["status"] in runtime.ACTIVE
        ),
        None,
    )
    if existing is None and op["payload"].get("provider_binding") is not None:
        from corinthos.provider_service import ensure_dispatch

        ensure_dispatch(
            binding=op["payload"]["provider_binding"],
            cancelled=lambda: bool(_read_op(identity).get("cancel_requested")),
        )
    run = existing or runtime.start(
        project["root"],
        "orchestrator",
        provider=op["payload"]["provider"],
        provider_context=op["payload"].get("native_context"),
        provider_binding=op["payload"].get("provider_binding"),
        claims=_CLAIMS,
        instruction="Execute or resume this project's selected implementation groups using its local orchestrator skill. Selected groups: "
        + ", ".join(
            op["payload"].get("group_ids")
            or [str(row["group"]) for row in pending_groups(project["root"])]
        )
        + ". Do not execute unselected groups. Read README, context and supporting context_agents before project work.",
    )
    run = _wait_run(identity, project["root"], run["run_id"])
    return {
        "run": {
            "root": project["root"],
            "project_id": project["project_id"],
            "run_id": run["run_id"],
        },
        "message": "Orchestrator execution finished; apply its isolated changes explicitly.",
    }


def perform(identity):
    op = _read_op(identity)
    _change_op(identity, status="RUNNING", phase="Preparing")
    try:
        _check_cancel(identity)
        if op["kind"] in {"create", "import"}:
            result = _creation_work(identity, op)
        elif op["kind"] == "provider":
            from corinthos import provider_service

            result = provider_service.perform(identity, op)
        elif op["kind"] == "conversation":
            result = _conversation_work(identity, op)
        elif op["kind"] == "execute":
            result = _task_work(identity, op)
        elif op["kind"] in {"lifecycle", "repository", "integration"}:
            result = _management_work(identity, op)
        elif op["kind"] == "action":
            project, payload = _project(op["project"]), op["payload"]
            if payload.get("engine"):
                from corinthos.engine import api

                api.cancel(project["root"], payload["run_id"])
                while run_get(project, payload["run_id"])["status"] == "RUNNING":
                    time.sleep(0.1)
                result = {"cancelled": payload["run_id"], "engine": True}
            elif payload["action"] == "apply":
                applied = runtime.integrate(project["root"], payload["run_id"])
                result = {
                    "run_id": payload["run_id"],
                    "applied_count": len(applied["integrated_paths"]),
                    "integrated_paths": [name[:256] for name in applied["integrated_paths"][:20]],
                }
            elif payload["action"] == "discard":
                result = runtime.discard(
                    project["root"], payload["run_id"], summary=payload["summary"]
                )
                _forget_conversation_run(project, payload["run_id"])
            else:
                runtime.cancel(project["root"], payload["run_id"])
                while runtime.get(project["root"], payload["run_id"])["status"] in runtime.ACTIVE:
                    time.sleep(0.1)
                result = {"cancelled": payload["run_id"]}
        else:
            raise IntegrityError("Unknown GUI operation.")
        _change_op(
            identity,
            status="SUCCEEDED",
            result=result,
            project=result.get("project", op.get("project")),
            message=result.get("message", "Operation completed."),
            phase="Complete",
            **({"progress_percent": 100} if op["kind"] == "import" else {}),
        )
    except Exception as error:
        status = "CANCELLED" if isinstance(error, (Cancelled, CancelledError)) else "FAILED"
        message = (
            "Cancelled; any allocated project/import state was retained."
            if isinstance(error, (Cancelled, CancelledError))
            else str(error)[:2048]
        )
        if op["kind"] == "conversation":
            _update_message(
                op["payload"]["conversation_id"], identity, status=status, error=message
            )
        if op["kind"] in {"create", "import"} and _read_op(identity).get("stage"):
            try:
                _remove_stage(identity)
            except (IntegrityError, ConflictError, OSError) as cleanup:
                message += f" Owned staging was preserved: {cleanup}"
        _change_op(identity, status=status, error=message, phase="Stopped")
