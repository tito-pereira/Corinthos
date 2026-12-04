# SPDX-License-Identifier: MPL-2.0
"""Recoverable project lifecycle; remote repositories are never purged."""

import json
import os
import re
import shutil
import sqlite3
import stat
import time
from concurrent.futures import CancelledError
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from uuid import uuid4

from corinthos.engine.store import EngineStore, now
from corinthos.errors import ConflictError
from corinthos.filesystem import atomic_json, file_lock, plain_path, read_json
from corinthos.repositories import (
    _git,
    capture_repository_clues,
    configure_repository,
    github_repository_name,
    verify_repository_clues,
)
from corinthos.user_state import state_root, update_state


def _meta(store):
    with store.connect() as db:
        return dict(db.execute("SELECT key,value FROM engine_meta"))


def _set_meta(store, **values):
    with store.connect() as db:
        db.executemany(
            "INSERT OR REPLACE INTO engine_meta VALUES(?,?)",
            [(key, str(value)) for key, value in values.items()],
        )


def _state(catalog, store, state, *, clues=None, source_updated=None):
    previous = _meta(store)
    retained = _saved(catalog, store.project_id)
    if source_updated is None:
        source_updated = bool(retained.get("source_updated"))
    journal = store.base / "lifecycle.json"
    atomic_json(
        journal,
        {
            "version": 1,
            "project_id": store.project_id,
            "state": state,
            "updated_at": now(),
            "source_updated": bool(source_updated),
        },
    )
    _set_meta(store, lifecycle=state)
    with catalog._connect() as db:
        db.execute(
            "INSERT INTO project_lifecycle(project_id,state,trashed_at,previous_status,clues,source_updated) "
            "VALUES(?,?,?,?,?,?) ON CONFLICT(project_id) DO UPDATE SET state=excluded.state,"
            "clues=COALESCE(excluded.clues,project_lifecycle.clues),"
            "source_updated=CASE WHEN ? IS NULL THEN project_lifecycle.source_updated ELSE excluded.source_updated END",
            (
                store.project_id,
                state,
                now(),
                previous.get("status", "created"),
                json.dumps(clues) if clues is not None else None,
                int(bool(source_updated)),
                source_updated,
            ),
        )


def _saved(catalog, identity):
    with catalog._connect() as db:
        row = db.execute(
            "SELECT * FROM project_lifecycle WHERE project_id=?", (identity,)
        ).fetchone()
    return dict(row) if row else {}


def _check_cancel(cancelled):
    if cancelled():
        raise CancelledError("Project lifecycle operation cancelled; retained data is recoverable.")


def _busy(project, exclude_operation=None):
    """The locks protect engine work; queued GUI work needs its own admission check."""
    from corinthos import runtime

    root = Path(project["root"])
    for path in (state_root() / "gui/operations").glob("*.json"):
        operation = read_json(path)
        if not isinstance(operation, dict) or operation.get("operation_id") == exclude_operation:
            continue
        bound = operation.get("project") or {}
        if (
            bound.get("project_id") == project["project_id"]
            and operation.get("status") in runtime.ACTIVE
        ):
            identity = operation.get("operation_id")
            valid_owner = (
                isinstance(identity, str)
                and re.fullmatch(r"[a-f0-9]{32}", identity)
                and path.stem == identity
                and operation.get("run_id") == identity
                and type(operation.get("created_at")) in {int, float}
            )
            if valid_owner:
                with file_lock(path.with_suffix(".lock"), blocking=False):
                    operation = read_json(path)
                    if not isinstance(operation, dict) or operation.get("operation_id") != identity:
                        raise ConflictError(
                            "GUI operation identity changed; retained data was preserved."
                        )
                    if operation.get("status") not in runtime.ACTIVE:
                        continue
                    if not runtime._alive(state_root() / "gui", operation):
                        operation.update(
                            status="INTERRUPTED",
                            error="The operation worker exited. Owned staging and isolated outputs were preserved.",
                            updated_at=time.time(),
                        )
                        atomic_json(path, operation)
                        continue
            raise ConflictError(
                "This project has active or queued work; stop it and wait before changing its lifecycle."
            )
    runs = read_json(root / "agents/runtime/runs.json", {})
    for run in runs.values():
        if run.get("status") in runtime.ACTIVE and runtime._alive(root, run):
            raise ConflictError(
                "This project's worker has not stopped; wait before changing its lifecycle."
            )


@contextmanager
def _owned(
    catalog,
    identity,
    exclude_operation=None,
    *,
    repository=None,
    atlas_slot=None,
    reserve_slot=False,
):
    with ExitStack() as ownership:
        with file_lock(catalog.home / "state/catalog.lock"):
            project = catalog.get(identity, include_trashed=True)
            store = EngineStore(project["root"])
            ownership.enter_context(file_lock(store.base / "project.lock", blocking=False))
            ownership.enter_context(file_lock(store.base / "run.lock", blocking=False))
            _busy(project, exclude_operation)
        if reserve_slot and project["lifecycle"] == "active":
            raise ValueError("Only projects in Trash can be restored.")
        with catalog._operation(
            identity,
            store.source_root,
            additional_source=repository,
            atlas_slot=atlas_slot,
            reserve_slot=reserve_slot,
            recover=True,
        ) as (owner, slot):
            _recover_replacement(catalog, store)
            _recover_update(catalog, store)
            yield project, store, owner, slot


def trash(catalog, identity, *, exclude_operation=None):
    with _owned(catalog, identity, exclude_operation) as (project, store, _, _):
        if project["lifecycle"] == "active":
            clues = (
                capture_repository_clues(store.source_root) if store.source_root.is_dir() else {}
            )
        with file_lock(catalog.home / "state/catalog.lock"):
            if project["lifecycle"] == "active":
                _state(catalog, store, "trashed", clues=clues, source_updated=False)
            with catalog._connect() as db:
                db.execute("DELETE FROM atlas_slots WHERE project_id=?", (identity,))
                db.execute("DELETE FROM atlas_registered_projects WHERE project_id=?", (identity,))
        update_state(
            "recent-projects.json",
            {"version": 1, "projects": []},
            lambda value: {
                **value,
                "projects": [
                    row for row in value.get("projects", []) if row.get("project_id") != identity
                ],
            },
        )
    return {
        "project_id": identity,
        "root": project["root"],
        "status": "trashed",
        "message": "Project moved to Corinthos Trash; source and history retained.",
    }


def _remote_main(repository, *, cancelled=lambda: False):
    code, result = _git(
        repository,
        "ls-remote",
        "--heads",
        "origin",
        "refs/heads/main",
        check=False,
        cancelled=cancelled,
    )
    rows = result.splitlines()
    if code or len(rows) != 1 or not re.fullmatch(r"[a-f0-9]{40,64}\s+refs/heads/main", rows[0]):
        raise ValueError("GitHub main could not be checked; local source was preserved.")
    return rows[0].split()[0]


def inspect_restore(catalog, identity, repository=None, *, cancelled=lambda: False):
    project = catalog.get(identity, include_trashed=True)
    if project["lifecycle"] == "active":
        raise ValueError("Only projects in Trash can be restored.")
    store = EngineStore(project["root"])
    chosen = Path(repository or store.source_root).absolute()
    saved = _saved(catalog, identity)
    metadata = _meta(store)
    source_updated = bool(saved.get("source_updated"))
    result = {
        "project": project,
        "identified": False,
        "status": "needs_path",
        "needs_path": True,
        "repository": str(chosen),
        "source_kind": store.source_kind,
        "mode": store.repository_mode,
        "local_head": None,
        "remote_head": None,
        "update_available": False,
        "source_updated": source_updated,
        "analysis_incomplete": source_updated and metadata.get("analysis_status") != "current",
        "error": "Project identification failed.",
    }
    _check_cancel(cancelled)
    if not chosen.is_dir():
        return result
    if store.source_kind == "managed-local":
        if chosen != store.source_root:
            return result
        result.update(identified=True, status="identified", needs_path=False, error=None)
        return result
    chosen = Path(catalog._repository(chosen))
    retained = json.loads(saved.get("clues") or "{}")
    if not retained:
        retained = json.loads(metadata.get("repository_clues", "{}"))
    match = verify_repository_clues(chosen, retained)
    same_path = chosen == store.source_root
    # Non-Git/local-only source can be recognized by its bound path plus unchanged bytes or lineage.
    identified = match["identified"] or (
        same_path
        and not retained.get("remote")
        and match["remote_match"] is None
        and (
            match["history_match"] is True
            or match["current"]["fingerprint"] == retained.get("fingerprint")
        )
    )
    if not identified:
        result["status"] = "uncertain"
        return result
    for other in catalog.list():
        if other["project_id"] != identity and other.get("repository") == str(chosen):
            result.update(
                status="already_registered",
                error="This repository belongs to another active project.",
            )
            return result
    result.update(
        identified=True,
        needs_path=False,
        status="identified",
        error=None,
        local_head=match["current"].get("head"),
        source_changed=match["source_changed"],
    )
    if result["local_head"] and match["remote_match"] is True:
        try:
            result["remote_head"] = _remote_main(chosen, cancelled=cancelled)
            result["update_available"] = result["remote_head"] != result["local_head"]
            if result["update_available"]:
                result["status"] = "update_available"
        except ValueError as error:
            result["remote_error"] = str(error)
    return result


def _tree(path):
    plain_path(path)
    for child in path.rglob("*"):
        plain_path(child, file=child.is_file())


def _remove(path):
    if not path.exists():
        return
    _tree(path)

    def writable(function, name, _error):
        os.chmod(name, stat.S_IWRITE | stat.S_IREAD)
        function(name)

    shutil.rmtree(path, onerror=writable)


def _github_origin(source, expected):
    expected_name = github_repository_name(expected)
    code, remote = _git(source, "remote", "get-url", "origin", check=False)
    if code or not expected_name or github_repository_name(remote) != expected_name:
        raise ValueError(
            "Update requires the retained matching GitHub origin; local source was preserved."
        )
    code, staging_remote = _git(source.parent, "ls-remote", "--get-url", remote, check=False)
    if code or github_repository_name(staging_remote) != expected_name:
        raise ValueError("GitHub origin changed for source staging; local source was preserved.")
    return remote


def _stage_main(source, cancelled, expected_remote):
    _check_cancel(cancelled)
    _github_origin(source, expected_remote)
    revision = _remote_main(source, cancelled=cancelled)
    remote = _github_origin(source, expected_remote)
    stage = source.parent / (".corinthos-main-" + uuid4().hex)
    hooks = stage.parent / (stage.name + "-hooks")
    hooks.mkdir()
    try:
        _git(
            source.parent,
            "-c",
            "protocol.ext.allow=never",
            "-c",
            f"core.hooksPath={hooks.as_posix()}",
            "clone",
            "--no-hardlinks",
            "--no-checkout",
            "--",
            remote,
            str(stage),
            cancelled=cancelled,
        )
        _git(
            stage,
            "-c",
            f"core.hooksPath={hooks.as_posix()}",
            "checkout",
            "-B",
            "main",
            revision,
            cancelled=cancelled,
        )
        if (
            _git(stage, "rev-parse", "HEAD")[1] != revision
            or _git(stage, "status", "--porcelain")[1]
        ):
            raise ValueError("The staged main checkout did not match the selected revision.")
        _tree(stage)
        return stage, revision
    except Exception:
        _remove(stage)
        raise
    finally:
        _remove(hooks)


def _recover_replacement(catalog, store):
    journal = store.base / "source-replacement.json"
    value = read_json(journal)
    if value is None or value.get("status") in {"complete", "rolled_back"}:
        return
    source = store.source_root
    stage = Path(value.get("stage", ""))
    previous = Path(value.get("previous", ""))
    if (
        value.get("version") != 1
        or value.get("source") != str(source)
        or value.get("status") not in {"prepared", "published"}
        or stage.parent != source.parent
        or previous.parent != source.parent
        or not re.fullmatch(r"\.corinthos-main-[a-f0-9]{32}", stage.name)
        or not re.fullmatch(r"\.corinthos-previous-[a-f0-9]{32}", previous.name)
    ):
        raise ValueError("Source replacement journal is invalid; retained data was preserved.")
    for path in (source, stage, previous):
        plain_path(path)
        if path == catalog.home or path in catalog.home.parents or catalog.home in path.parents:
            raise ValueError("Source replacement recovery cannot touch managed project data.")
    if not source.exists():
        if not previous.is_dir():
            raise ValueError(
                "Interrupted source replacement needs recovery; retained data was preserved."
            )
        _tree(previous)
        previous.rename(source)
        _remove(stage)
        atomic_json(journal, {**value, "status": "rolled_back"})
        return
    if previous.exists():
        revision = value.get("revision", "")
        if (
            stage.exists()
            or not re.fullmatch(r"[a-f0-9]{40,64}", revision)
            or _git(source, "rev-parse", "HEAD")[1] != revision
        ):
            raise ValueError(
                "Interrupted source replacement needs recovery; both copies were preserved."
            )
        metadata = _meta(store)
        if (
            metadata.get("restore_main_revision") != revision
            or metadata.get("analysis_status") != "current"
        ):
            _set_meta(store, restore_main_revision=revision, analysis_status="incomplete")
            _archive(store)
            _state(catalog, store, "trashed", source_updated=True)
        _replacement_boundary(previous, store, partial_cleanup=True)
        _remove(previous)
    else:
        _remove(stage)
    atomic_json(journal, {**value, "status": "complete"})


def _recover_update(catalog, store):
    journal = store.base / "source-update.json"
    value = read_json(journal)
    if value is None or value.get("status") in {"complete", "aborted"}:
        return
    if (
        value.get("version") != 1
        or value.get("source") != str(store.source_root)
        or value.get("status") != "prepared"
        or not re.fullmatch(r"[a-f0-9]{40,64}", value.get("revision", ""))
        or not re.fullmatch(r"[a-f0-9]{40,64}", value.get("previous_head", ""))
    ):
        raise ValueError("Source update journal is invalid; retained data was preserved.")
    head = _git(store.source_root, "rev-parse", "HEAD")[1]
    if head == value["revision"]:
        _set_meta(store, restore_main_revision=head, analysis_status="incomplete")
        _archive(store)
        _state(catalog, store, "trashed", source_updated=True)
        status = "complete"
    elif head == value["previous_head"]:
        status = "aborted"
    else:
        raise ValueError("Interrupted source update needs recovery; current source was preserved.")
    atomic_json(journal, {**value, "status": status})


def _replacement_boundary(source, store, *, partial_cleanup=False):
    plain_path(source)
    git_directory = source / ".git"
    if not git_directory.is_dir() and not (partial_cleanup and not git_directory.exists()):
        raise ValueError(
            "Replacing a linked Git worktree is unsupported; its source was preserved."
        )
    common = source / ".git/commondir"
    if common.exists():
        raise ValueError("External Git storage was preserved; select an ordinary checkout.")
    for pointer in (source / ".git/worktrees").glob("*/gitdir"):
        plain_path(pointer, file=True)
        target = Path(pointer.read_text().strip()).absolute()
        if not target.is_relative_to(store.root / "agents"):
            raise ValueError(
                "Another linked worktree uses this checkout; its source was preserved."
            )
    for child in source.rglob("*"):
        plain_path(child, file=child.is_file())
        if child.name.casefold() == ".git" and child.parent != source:
            raise ValueError(
                "Nested Git storage was preserved; select an ordinary standalone checkout."
            )


def _replace(source, stage, store, revision):
    _replacement_boundary(source, store)
    backup = source.parent / (".corinthos-previous-" + uuid4().hex)
    journal = store.base / "source-replacement.json"
    value = {
        "version": 1,
        "source": str(source),
        "stage": str(stage),
        "previous": str(backup),
        "status": "prepared",
        "revision": revision,
    }
    atomic_json(journal, value)
    source.rename(backup)
    try:
        stage.rename(source)
    except Exception:
        backup.rename(source)
        raise
    atomic_json(journal, {**value, "status": "published"})
    try:
        _remove(backup)
    except OSError:
        # A Windows handle may delay cleanup. The verified source is already live;
        # keep the journal and previous copy for recovery rather than claiming rollback.
        return
    atomic_json(journal, {**value, "status": "complete"})


def _archive(store):
    stamp = now()
    with store.connect() as db:
        db.execute("UPDATE engine_groups SET status='archived'")
        db.execute("UPDATE engine_tasks SET status='archived'")
        db.execute(
            "UPDATE engine_requests SET status='interrupted' WHERE status IN ('prepared','dispatched')"
        )
        db.execute(
            "UPDATE engine_runs SET status='interrupted',finished_at=? "
            "WHERE status IN ('prepared','running','cancel-requested')",
            (now(),),
        )
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "engine_integrations" in tables:
            db.execute(
                "UPDATE engine_integrations SET evidence=json_set(evidence,'$.archived',json('true'),'$.archived_at',?)",
                (stamp,),
            )
    runs_path = store.root / "agents/runtime/runs.json"
    runs = read_json(runs_path)
    if isinstance(runs, dict):
        for run in runs.values():
            run.update(
                archived=True,
                archived_at=stamp,
                archive_reason="Archived after source update; old output cannot be applied.",
            )
            if run.get("status") in {"STARTING", "RUNNING"}:
                run.update(status="INTERRUPTED", error=run["archive_reason"])
        atomic_json(runs_path, runs)


def restore(
    catalog,
    identity,
    strategy="maintain",
    repository=None,
    atlas_slot=None,
    analyzer=None,
    *,
    cancelled=lambda: False,
    phase=None,
    exclude_operation=None,
):
    if strategy not in {"maintain", "update"}:
        raise ValueError("Choose Maintain Local Version or Update Local Version.")
    stage = None
    with _owned(
        catalog,
        identity,
        exclude_operation,
        repository=repository,
        atlas_slot=atlas_slot,
        reserve_slot=True,
    ) as (project, store, owner, slot):
        source_updated = bool(_saved(catalog, identity).get("source_updated"))
        if project["lifecycle"] == "active":
            raise ValueError("Only projects in Trash can be restored.")
        check = inspect_restore(catalog, identity, repository, cancelled=cancelled)
        if not check["identified"]:
            raise ValueError(check.get("error") or "Project identification failed.")
        with file_lock(catalog.home / "state/catalog.lock"):
            _state(catalog, store, "restoring")
        incomplete = _meta(store).get("analysis_status") == "incomplete"
        try:
            if repository is not None and Path(repository).absolute() != store.source_root:
                configure_repository(
                    store.root,
                    store.repository_mode,
                    check["repository"],
                    locked=True,
                    operation_owner=owner,
                )
                store = EngineStore(store.root)
            if strategy == "update":
                if store.source_kind == "managed-local":
                    raise ValueError(
                        "No Repo projects restore their retained local source without GitHub updates."
                    )
                source = Path(catalog._repository(store.source_root))
                retained = json.loads(_saved(catalog, identity).get("clues") or "{}")
                if not retained:
                    retained = json.loads(_meta(store).get("repository_clues", "{}"))
                expected_remote = retained.get("remote")
                _github_origin(source, expected_remote)
                for other in catalog.list():
                    bound = Path(other["repository"]) if other.get("repository") else None
                    if (
                        other["project_id"] != identity
                        and bound is not None
                        and (bound == source or source in bound.parents or bound in source.parents)
                    ):
                        raise ValueError(
                            "Another active project uses this source tree; its code was preserved."
                        )
                if (
                    Path(_git(source, "rev-parse", "--show-toplevel")[1]).resolve()
                    != source.resolve()
                ):
                    raise ValueError(
                        "Select the exact repository checkout before replacing source."
                    )
                if phase:
                    phase("Downloading and verifying GitHub main")
                _replacement_boundary(source, store)
                stage, revision = _stage_main(source, cancelled, expected_remote)
                _check_cancel(cancelled)
                update_journal = store.base / "source-update.json"
                update = {
                    "version": 1,
                    "source": str(source),
                    "revision": revision,
                    "previous_head": _git(source, "rev-parse", "HEAD")[1],
                    "status": "prepared",
                }
                atomic_json(update_journal, update)
                clean = not _git(source, "status", "--porcelain")[1]
                branch = _git(source, "symbolic-ref", "--short", "HEAD", check=False)[1]
                normal = False
                if clean and branch == "main":
                    _git(
                        source,
                        "fetch",
                        "--no-tags",
                        str(stage),
                        "refs/heads/main",
                        cancelled=cancelled,
                    )
                    normal = (
                        _git(
                            source,
                            "-c",
                            "core.hooksPath=",
                            "merge",
                            "--ff-only",
                            revision,
                            check=False,
                            cancelled=cancelled,
                        )[0]
                        == 0
                    )
                    normal = normal and _git(source, "rev-parse", "HEAD")[1] == revision
                if not normal:
                    if phase:
                        phase("Replacing local checkout with verified GitHub main")
                    _replace(source, stage, store, revision)
                source_updated = True
                _set_meta(store, restore_main_revision=revision, analysis_status="stale")
                _state(catalog, store, "restoring", source_updated=True)
                _archive(store)
                atomic_json(update_journal, {**update, "status": "complete"})
                if phase:
                    phase("Refreshing technical analysis")
                if analyzer is None:
                    from corinthos.analysis import analyze_project

                    def analyzer(project):
                        return analyze_project(project, cancelled=cancelled)

                refreshed = catalog._import(project, analyzer, locked=True, _operation_owner=owner)
                incomplete = bool(refreshed.get("import_error"))
                _set_meta(store, analysis_status="incomplete" if incomplete else "current")
            _check_cancel(cancelled)
            with file_lock(catalog.home / "state/catalog.lock"):
                if catalog._source_recovery_pending(identity):
                    raise ConflictError(
                        "Source update recovery is incomplete; the project remains in Trash. "
                        "Close programs using the previous checkout and retry Restore."
                    )
                with catalog._connect() as db:
                    claim = db.execute(
                        "SELECT project_id,slot,source,additional_source FROM project_operation_reservations WHERE owner=?",
                        (owner,),
                    ).fetchone()
                    if (
                        claim is None
                        or claim["project_id"] != identity
                        or claim["slot"] != slot
                        or store.source_root
                        not in {
                            Path(claim["source"]),
                            Path(claim["additional_source"] or claim["source"]),
                        }
                    ):
                        raise ConflictError(
                            "Restore ownership changed; retained data was preserved."
                        )
                    if not incomplete:
                        db.execute("INSERT INTO atlas_slots VALUES(?,?)", (identity, slot))
                _state(
                    catalog,
                    store,
                    "trashed" if incomplete else "active",
                    source_updated=source_updated,
                )
                with catalog._connect() as db:
                    db.execute("DELETE FROM project_operation_reservations WHERE owner=?", (owner,))
            result = catalog.get(identity, include_trashed=incomplete)
            return {
                "project": result,
                "source_updated": source_updated,
                "analysis_incomplete": incomplete,
                "message": "Project restored; source updated, analysis incomplete."
                if incomplete
                else "Project restored; old tasks remain stopped.",
            }
        except Exception:
            _recover_update(catalog, store)
            source_updated = source_updated or bool(_saved(catalog, identity).get("source_updated"))
            _state(catalog, store, "trashed", source_updated=source_updated)
            raise
        finally:
            if stage is not None and stage.exists():
                _remove(stage)


def purge(catalog, identity, *, exclude_operation=None):
    with file_lock(catalog.home / "state/catalog.lock"):
        # A previous removal can have deleted the database before failing. The catalog
        # tombstone remains the authority for retrying that exact owned directory.
        root = catalog._root(identity)
        rows = [row for row in catalog._rows() if row["project_id"] == identity]
        if not rows or Path(rows[0]["root"]) != root or root.parent != catalog.directory:
            raise ValueError("Permanent deletion is outside the owned project directory.")
        project = rows[0]
        if project["lifecycle"] == "active":
            raise ValueError("Only projects in Trash can be permanently deleted.")
        if catalog._source_recovery_pending(identity):
            raise ConflictError(
                "Retry Restore to recover the interrupted source update before permanent deletion."
            )
        plain_path(root)
        if root.exists():
            _tree(root)
            base = root / "agents/state"
            marker = read_json(base / "project.json")
            expected = {
                "version": 1,
                "project_id": identity,
                "root": str(root),
                "catalog_home": str(catalog.home),
            }
            if marker != expected and (marker is not None or project["lifecycle"] != "purging"):
                raise ValueError(
                    "The retained project ownership marker differs; data was preserved."
                )
            with (
                file_lock(base / "project.lock", blocking=False),
                file_lock(base / "run.lock", blocking=False),
            ):
                _busy(project, exclude_operation)
                database = base / "application.sqlite3"
                if database.exists():
                    with closing(sqlite3.connect(database)) as db, db:
                        metadata = dict(db.execute("SELECT key,value FROM engine_meta"))
                        if metadata.get("project_id") != identity or metadata.get("root") != str(
                            root
                        ):
                            raise ValueError(
                                "The retained database identity differs; data was preserved."
                            )
                        db.execute(
                            "INSERT OR REPLACE INTO engine_meta VALUES('lifecycle','purging')"
                        )
                elif project["lifecycle"] != "purging":
                    raise ValueError("The retained database is unavailable; data was preserved.")
                with catalog._connect() as db:
                    db.execute(
                        "UPDATE project_lifecycle SET state='purging' WHERE project_id=?",
                        (identity,),
                    )
        # Locks are inside the owned root and must be closed before Windows removes it.
        _busy(project, exclude_operation)
        _remove(root)
        with catalog._connect() as db:
            for table in (
                "atlas_slots",
                "atlas_registered_projects",
                "project_lifecycle",
                "project_operation_reservations",
                "projects",
            ):
                db.execute(f"DELETE FROM {table} WHERE project_id=?", (identity,))
    return {
        "project_id": identity,
        "root": str(root),
        "status": "purged",
        "message": "Corinthos project data permanently deleted; external repositories preserved.",
    }


def seed_local_source(project, source):
    store = EngineStore(project["root"])
    if store.source_kind != "managed-local":
        raise ValueError("Only No Repo imports can seed managed source.")
    source = Path(source).absolute()
    _tree(source)
    from corinthos.runtime import _SKIP

    with file_lock(store.base / "run.lock", blocking=False):
        for current, folders, names in os.walk(source):
            folders[:] = [name for name in folders if name not in _SKIP]
            relative = Path(current).relative_to(source)
            destination = store.source_root / relative
            destination.mkdir(parents=True, exist_ok=True)
            for name in names:
                if name in _SKIP:
                    continue
                target = destination / name
                if target.exists():
                    raise ValueError("Existing managed source was preserved during import.")
                shutil.copyfile(Path(current) / name, target)
        _git(store.source_root, "add", "--all")
        if _git(store.source_root, "status", "--porcelain")[1]:
            _git(
                store.source_root,
                "-c",
                "user.name=Corinthos",
                "-c",
                "user.email=corinthos@localhost",
                "-c",
                "core.hooksPath=",
                "commit",
                "-m",
                "Import local source",
            )
