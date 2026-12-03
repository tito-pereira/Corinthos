# SPDX-License-Identifier: MPL-2.0
import json
import time
from concurrent.futures import CancelledError
from uuid import uuid4

import pytest
from test_project_lifecycle import analysis, git, remote_source, source

from corinthos import lifecycle, runtime
from corinthos.engine.integration import _SCHEMA
from corinthos.engine.store import EngineStore
from corinthos.errors import ConflictError
from corinthos.filesystem import atomic_json, file_lock, read_json
from corinthos.projects import ProjectCatalog
from corinthos.user_state import state_root


def test_dead_gui_operation_does_not_block_trash_recovery(tmp_path):
    project = ProjectCatalog(tmp_path / "home").create("Interrupted")
    identity = uuid4().hex
    path = state_root() / "gui/operations" / (identity + ".json")
    atomic_json(
        path,
        {
            "operation_id": identity,
            "run_id": identity,
            "status": "RUNNING",
            "created_at": 0,
            "project": project,
            "stage": "retained-output",
        },
    )
    ProjectCatalog(tmp_path / "home").trash(project["project_id"])
    result = read_json(path)
    assert result["status"] == "INTERRUPTED"
    assert result["stage"] == "retained-output"


@pytest.mark.parametrize("live", [False, True])
def test_new_or_owned_gui_operation_still_blocks_trash(tmp_path, live):
    catalog = ProjectCatalog(tmp_path / "home")
    project = catalog.create("Busy")
    identity = uuid4().hex
    path = state_root() / "gui/operations" / (identity + ".json")
    atomic_json(
        path,
        {
            "operation_id": identity,
            "run_id": identity,
            "status": "RUNNING" if live else "STARTING",
            "created_at": time.time(),
            "project": project,
        },
    )
    from contextlib import nullcontext

    with file_lock(runtime._owner_path(identity)) if live else nullcontext():
        with pytest.raises(ConflictError, match="active or queued"):
            catalog.trash(project["project_id"])
    assert read_json(path)["status"] in runtime.ACTIVE


def test_non_github_update_is_rejected_but_maintain_remains_available(tmp_path):
    repo, _, _ = remote_source(tmp_path)
    catalog = ProjectCatalog(tmp_path / "home")
    project = catalog.create("Local origin", repository=repo)
    catalog.trash(project["project_id"])
    original = git(repo, "rev-parse", "HEAD")
    assert not catalog.inspect_restore(project["project_id"])["update_available"]
    with pytest.raises(ValueError, match="GitHub"):
        catalog.restore(project["project_id"], strategy="update", analyzer=analysis)
    assert git(repo, "rev-parse", "HEAD") == original
    assert catalog.restore(project["project_id"])["project"]["project_id"] == project["project_id"]


@pytest.mark.parametrize("linked,clean", [(False, False), (True, False), (False, True)])
def test_update_preserves_nested_git_repositories(tmp_path, monkeypatch, linked, clean):
    repo, _, _ = remote_source(tmp_path, monkeypatch)
    embedded = repo / "embedded"
    if linked:
        (tmp_path / "independent").mkdir()
        independent = source(tmp_path / "independent")
        git(independent, "worktree", "add", "-b", "embedded", str(embedded))
    else:
        embedded.mkdir()
        git(embedded, "init", "-b", "main")
        (embedded / "kept.txt").write_text("Independent source")
    if clean:
        (repo / ".git/info/exclude").write_text("embedded/\n")
        assert git(repo, "status", "--porcelain") == ""
    original = git(repo, "rev-parse", "HEAD")
    catalog = ProjectCatalog(tmp_path / "home")
    project = catalog.create("Nested", repository=repo)
    catalog.trash(project["project_id"])
    with pytest.raises(ValueError, match="[Nn]ested"):
        catalog.restore(project["project_id"], strategy="update", analyzer=analysis)
    assert git(repo, "rev-parse", "HEAD") == original
    assert (embedded / ".git").exists()
    assert (embedded / ("code.py" if linked else "kept.txt")).is_file()


def test_recovery_does_not_delete_nested_git_from_previous_checkout(tmp_path, monkeypatch):
    repo, remote, revision = remote_source(tmp_path, monkeypatch)
    nested = repo / "embedded"
    nested.mkdir()
    git(nested, "init", "-b", "main")
    (nested / "kept.txt").write_text("Independent history")
    catalog = ProjectCatalog(tmp_path / "home")
    project = catalog.create("Interrupted swap", repository=repo)
    catalog.trash(project["project_id"])
    store = EngineStore(project["root"])
    previous = repo.parent / (".corinthos-previous-" + uuid4().hex)
    stage = repo.parent / (".corinthos-main-" + uuid4().hex)
    repo.rename(previous)
    git(tmp_path, "clone", "--no-hardlinks", str(remote), str(repo))
    lifecycle._set_meta(store, restore_main_revision=revision, analysis_status="current")
    atomic_json(
        store.base / "source-replacement.json",
        {
            "version": 1,
            "source": str(repo),
            "previous": str(previous),
            "stage": str(stage),
            "status": "published",
            "revision": revision,
        },
    )
    with pytest.raises(ValueError, match="[Nn]ested"):
        lifecycle._recover_replacement(catalog, store)
    assert (previous / "embedded/.git").is_dir()
    assert (previous / "embedded/kept.txt").read_text() == "Independent history"
    assert git(repo, "rev-parse", "HEAD") == revision


def test_archiving_preserves_integration_and_runtime_outcomes(tmp_path):
    project = ProjectCatalog(tmp_path / "home").create("History")
    store = EngineStore(project["root"])
    statuses = [
        "integrated_local",
        "merged_remotely",
        "merge_outcome_unknown",
        "awaiting_authorization",
    ]
    with store.connect() as db:
        db.executescript(_SCHEMA)
        for index, status in enumerate(statuses):
            db.execute(
                "INSERT INTO engine_integrations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    str(index),
                    "run",
                    "group",
                    str(store.root),
                    None,
                    None,
                    None,
                    status,
                    None,
                    "{}",
                    "Original evidence",
                    "2026-12-03",
                ),
            )
    identity = uuid4().hex
    run = {
        "run_id": identity,
        "project_id": store.project_id,
        "root": str(store.root),
        "status": "SUCCEEDED",
        "integrated": False,
        "error": "Original terminal detail",
        "created_at": 0,
        "claims": ["repo/result.txt"],
        "workspace": str(store.root / "agents/runtime/runs" / identity / "workspace"),
    }
    atomic_json(store.root / "agents/runtime/runs.json", {identity: run})
    lifecycle._archive(store)
    with store.connect() as db:
        rows = list(
            db.execute("SELECT status,evidence,error FROM engine_integrations ORDER BY rowid")
        )
    assert [row[0] for row in rows] == statuses
    assert all(json.loads(row[1])["archived"] is True for row in rows)
    assert all(row[2] == "Original evidence" for row in rows)
    retained = runtime.get(store.root, identity)
    assert {key: retained[key] for key in ("status", "integrated", "error")} == {
        key: run[key] for key in ("status", "integrated", "error")
    }
    assert retained["archived"] is True
    with pytest.raises(ConflictError, match="[Aa]rchived"):
        runtime.integrate(store.root, identity)


def test_default_restore_analyzer_receives_cancellation(tmp_path, monkeypatch):
    from corinthos import analysis as analysis_module

    repo, _, revision = remote_source(tmp_path, monkeypatch)
    catalog = ProjectCatalog(tmp_path / "home")
    project = catalog.create("Cancelled analysis", repository=repo)
    catalog.trash(project["project_id"])
    cancel = {"requested": False, "observed": False}

    def analyzer(project, *, cancelled=lambda: False):
        cancel["requested"] = True
        cancel["observed"] = cancelled()
        raise CancelledError("Fixture cancellation")

    monkeypatch.setattr(analysis_module, "analyze_project", analyzer)
    with pytest.raises(CancelledError):
        catalog.restore(
            project["project_id"], strategy="update", cancelled=lambda: cancel["requested"]
        )
    assert cancel["observed"] is True
    assert git(repo, "rev-parse", "HEAD") == revision
    assert catalog.inspect_restore(project["project_id"])["source_updated"]
