# SPDX-License-Identifier: MPL-2.0
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

from corinthos.engine.store import EngineStore
from corinthos.filesystem import atomic_json
from corinthos.projects import ProjectCatalog
from corinthos.user_state import state_root, update_state
from corinthos.workspace import open_project


def git(root, *args):
    return subprocess.check_output(
        ["git", "-C", str(root), *args], text=True, stderr=subprocess.STDOUT
    ).strip()


def source(tmp_path):
    path = tmp_path / "source"
    path.mkdir()
    git(path, "init", "-b", "main")
    git(path, "config", "user.name", "Fixture")
    git(path, "config", "user.email", "fixture@example.invalid")
    (path / "code.py").write_text("value = 1\n")
    git(path, "add", ".")
    git(path, "commit", "-m", "Initial")
    return path


def remote_source(tmp_path, monkeypatch=None):
    upstream = source(tmp_path)
    remote = tmp_path / "origin.git"
    git(tmp_path, "clone", "--bare", "--no-hardlinks", str(upstream), str(remote))
    checkout = tmp_path / "checkout"
    git(tmp_path, "clone", "--no-hardlinks", str(remote), str(checkout))
    (upstream / "code.py").write_text("value = 3\n")
    git(upstream, "commit", "-am", "Advance main")
    git(upstream, "push", str(remote), "main")
    if monkeypatch is not None:
        from corinthos import lifecycle

        github = "https://github.com/corinthos-fixtures/source.git"
        git(checkout, "remote", "set-url", "origin", github)
        actual_git = lifecycle._git

        def network_fixture(root, *args, **kwargs):
            if "--get-url" not in args and any(
                name in args for name in ("ls-remote", "clone", "fetch")
            ):
                args = ("-c", f"url.{remote.as_posix()}.insteadOf={github}", *args)
            return actual_git(root, *args, **kwargs)

        monkeypatch.setattr(lifecycle, "_git", network_fixture)
    return checkout, remote, git(upstream, "rev-parse", "HEAD")


def analysis(project):
    assert project["_restoring_analysis"]
    assert project["lifecycle"] == "restoring"
    return {"ANALYSIS.md": "# Refreshed technical analysis\n"}


def test_no_repo_create_provisions_owned_git_and_trash_retains_source(tmp_path):
    catalog = ProjectCatalog(tmp_path / "home")
    project = catalog.create("Local", repository_mode="no_repo")
    root = Path(project["root"])
    code = root / "agents/Repo Simulation"
    assert git(code, "branch", "--show-current") == "main"
    assert git(code, "remote") == ""
    catalog.trash(project["project_id"])
    assert code.is_dir()
    assert catalog.list() == []
    assert catalog.trashed()[0]["project_id"] == project["project_id"]
    with pytest.raises(ValueError, match="Trash"):
        open_project(root)
    restored = catalog.restore(project["project_id"], atlas_slot=0)
    assert restored["project"]["project_id"] == project["project_id"]
    assert Path(restored["project"]["root"]) == root


def test_trash_cannot_be_resurrected_by_recents_and_releases_only_own_slot(tmp_path):
    catalog = ProjectCatalog(tmp_path / "home")
    first = catalog.create("First")
    second = catalog.create("Second")
    before = {row["project_id"]: row["atlas_slot"] for row in catalog.atlas()["projects"]}
    update_state(
        "recent-projects.json",
        {"version": 1, "projects": []},
        lambda _: {"version": 1, "projects": [first, second]},
    )
    catalog.trash(first["project_id"])
    rows = catalog.atlas()["projects"]
    assert [row["project_id"] for row in rows] == [second["project_id"]]
    assert rows[0]["atlas_slot"] == before[second["project_id"]]
    replacement = catalog.create("Replacement", atlas_slot=before[first["project_id"]])
    with pytest.raises(ValueError, match="occupied"):
        catalog.restore(first["project_id"], atlas_slot=before[first["project_id"]])
    assert catalog.get(replacement["project_id"])["lifecycle"] == "active"
    assert catalog.trashed()[0]["project_id"] == first["project_id"]


def test_maintain_preserves_source_documents_and_task_status(tmp_path):
    repo = source(tmp_path)
    catalog = ProjectCatalog(tmp_path / "home")
    project = catalog.create("External", "Authored purpose", repo)
    store = EngineStore(project["root"])
    idea = store.add("idea", title="Keep")
    group = store.add("group", idea_id=idea["id"], title="Work", worktree=str(repo))
    task = store.add("task", group_id=group["id"], title="Pending")
    context = {p.name: p.read_bytes() for p in (store.root / "context").iterdir()}
    catalog.trash(project["project_id"])
    (repo / "code.py").write_text("value = 2\n")
    result = catalog.restore(project["project_id"], strategy="maintain")
    assert not result["source_updated"]
    assert (repo / "code.py").read_text() == "value = 2\n"
    assert EngineStore(store.root).get("task", task["id"])["status"] == "pending"
    assert {p.name: p.read_bytes() for p in (store.root / "context").iterdir()} == context


def test_purge_only_removes_trashed_managed_data_and_preserves_external_repo(tmp_path):
    repo = source(tmp_path)
    catalog = ProjectCatalog(tmp_path / "home")
    external = catalog.create("External", repository=repo)
    with pytest.raises(ValueError, match="Trash"):
        catalog.purge(external["project_id"])
    catalog.trash(external["project_id"])
    catalog.purge(external["project_id"])
    assert (repo / "code.py").is_file()
    assert not Path(external["root"]).exists()
    local = catalog.create("Local")
    local_source = EngineStore(local["root"]).source_root
    catalog.trash(local["project_id"])
    catalog.purge(local["project_id"])
    assert not local_source.exists()
    assert catalog.trashed() == []


def test_update_replaces_dirty_source_with_pinned_main_and_archives_tasks(tmp_path, monkeypatch):
    repo, remote, revision = remote_source(tmp_path, monkeypatch)
    catalog = ProjectCatalog(tmp_path / "home")
    project = catalog.create("External", "Authored business purpose", repo)
    store = EngineStore(project["root"])
    idea = store.add("idea", title="Keep")
    group = store.add("group", idea_id=idea["id"], title="Work", worktree=str(repo))
    task = store.add("task", group_id=group["id"], title="Old")
    purpose = (store.root / "context/PROJECT.md").read_bytes()
    catalog.trash(project["project_id"])
    (repo / "code.py").write_text("uncommitted local code\n")
    (repo / "untracked.py").write_text("old scratch\n")
    check = catalog.inspect_restore(project["project_id"])
    assert check["identified"] and check["update_available"]
    result = catalog.restore(project["project_id"], strategy="update", analyzer=analysis)
    assert result["source_updated"] and not result["analysis_incomplete"]
    assert git(repo, "rev-parse", "HEAD") == revision
    assert (repo / "code.py").read_text() == "value = 3\n"
    assert not (repo / "untracked.py").exists()
    assert EngineStore(store.root).get("task", task["id"])["status"] == "archived"
    assert (store.root / "context/PROJECT.md").read_bytes() == purpose
    assert remote.is_dir()


def test_update_analysis_failure_retains_new_source_in_recoverable_trash(tmp_path, monkeypatch):
    repo, _, revision = remote_source(tmp_path, monkeypatch)
    catalog = ProjectCatalog(tmp_path / "home")
    project = catalog.create("External", repository=repo)
    catalog.trash(project["project_id"])

    def failed_analysis(_):
        raise ValueError("Fixture analysis unavailable")

    result = catalog.restore(project["project_id"], strategy="update", analyzer=failed_analysis)
    assert result["source_updated"] and result["analysis_incomplete"]
    assert git(repo, "rev-parse", "HEAD") == revision
    assert catalog.list() == []
    assert catalog.trashed()[0]["lifecycle"] == "trashed"
    assert "Fixture analysis unavailable" in result["project"]["import_error"]
    catalog = ProjectCatalog(tmp_path / "home")
    inspection = catalog.inspect_restore(project["project_id"])
    assert inspection["identified"] and not inspection["update_available"]
    assert inspection["source_updated"] and inspection["analysis_incomplete"]
    maintained = catalog.restore(project["project_id"], strategy="maintain")
    assert maintained["analysis_incomplete"] and maintained["source_updated"]
    assert catalog.list() == []
    recovered = catalog.restore(project["project_id"], strategy="update", analyzer=analysis)
    assert not recovered["analysis_incomplete"]
    assert catalog.get(project["project_id"])["lifecycle"] == "active"


def test_failed_download_preserves_source_and_retained_project(tmp_path, monkeypatch):
    repo, remote, _ = remote_source(tmp_path, monkeypatch)
    catalog = ProjectCatalog(tmp_path / "home")
    project = catalog.create("External", repository=repo)
    catalog.trash(project["project_id"])
    previous = git(repo, "rev-parse", "HEAD")
    remote.rename(tmp_path / "offline-origin.git")
    with pytest.raises(ValueError, match="main could not be checked"):
        catalog.restore(project["project_id"], strategy="update", analyzer=analysis)
    assert git(repo, "rev-parse", "HEAD") == previous
    assert catalog.trashed()[0]["project_id"] == project["project_id"]


def test_unrelated_replacement_path_is_rejected_and_queued_work_blocks_trash(tmp_path):
    repo = source(tmp_path)
    catalog = ProjectCatalog(tmp_path / "home")
    project = catalog.create("External", repository=repo)
    job = state_root() / "gui/operations/queued.json"
    atomic_json(job, {"operation_id": "queued", "status": "STARTING", "project": project})
    with pytest.raises(Exception, match="active or queued"):
        catalog.trash(project["project_id"])
    catalog.trash(project["project_id"], exclude_operation="queued")
    unrelated = tmp_path / "unrelated"
    unrelated.mkdir()
    (unrelated / "code.py").write_text("different project\n")
    assert not catalog.inspect_restore(project["project_id"], unrelated)["identified"]
    with pytest.raises(ValueError, match="Project identification failed"):
        catalog.restore(project["project_id"], repository=unrelated, exclude_operation="queued")


def test_purge_retries_after_interrupted_directory_removal(tmp_path, monkeypatch):
    from corinthos import lifecycle

    catalog = ProjectCatalog(tmp_path / "home")
    project = catalog.create("Local")
    catalog.trash(project["project_id"])
    remove = lifecycle._remove

    def interrupted(path):
        database = path / "agents/state/application.sqlite3"
        database.unlink()
        raise OSError("Fixture deletion interrupted")

    monkeypatch.setattr(lifecycle, "_remove", interrupted)
    with pytest.raises(OSError, match="interrupted"):
        catalog.purge(project["project_id"])
    assert catalog.trashed()[0]["lifecycle"] == "purging"
    assert catalog.get(project["project_id"], include_trashed=True)["status"] == "unavailable"
    monkeypatch.setattr(lifecycle, "_remove", remove)
    catalog.purge(project["project_id"])
    assert not Path(project["root"]).exists()
    assert catalog.trashed() == []


def test_no_repo_import_copies_selected_code_and_preserves_original(tmp_path):
    repo = source(tmp_path)
    catalog = ProjectCatalog(tmp_path / "home")
    project = catalog.import_project(
        repo, repository_mode="no_repo", analyzer=lambda _: {"ANALYSIS.md": "Copied source"}
    )
    owned = EngineStore(project["root"]).source_root
    assert owned != repo
    assert (owned / "code.py").read_bytes() == (repo / "code.py").read_bytes()
    assert git(owned, "remote") == ""
    catalog.trash(project["project_id"])
    catalog.purge(project["project_id"])
    assert repo.is_dir() and (repo / ".git").is_dir()


def test_interrupted_source_swap_recovers_previous_checkout_before_restore(tmp_path):
    repo, _, _ = remote_source(tmp_path)
    catalog = ProjectCatalog(tmp_path / "home")
    project = catalog.create("External", repository=repo)
    catalog.trash(project["project_id"])
    original = git(repo, "rev-parse", "HEAD")
    store = EngineStore(project["root"])
    previous = repo.parent / ".corinthos-previous-0123456789abcdef0123456789abcdef"
    stage = repo.parent / ".corinthos-main-0123456789abcdef0123456789abcdef"
    repo.rename(previous)
    stage.mkdir()
    (stage / "unverified").write_text("interrupted download")
    atomic_json(
        store.base / "source-replacement.json",
        {
            "version": 1,
            "source": str(repo),
            "previous": str(previous),
            "stage": str(stage),
            "status": "prepared",
            "revision": "0" * 40,
        },
    )
    operation_id = uuid4().hex
    operation_path = state_root() / "gui/operations" / (operation_id + ".json")
    atomic_json(
        operation_path,
        {
            "operation_id": operation_id,
            "run_id": operation_id,
            "status": "RUNNING",
            "created_at": 0,
            "project": project,
        },
    )
    catalog.restore(project["project_id"], strategy="maintain")
    assert git(repo, "rev-parse", "HEAD") == original
    assert not previous.exists() and not stage.exists()
    from corinthos.filesystem import read_json

    assert read_json(operation_path)["status"] == "INTERRUPTED"


def test_interrupted_fast_forward_cannot_restore_stale_analysis_as_current(tmp_path):
    repo, _, revision = remote_source(tmp_path)
    catalog = ProjectCatalog(tmp_path / "home")
    project = catalog.create("External", repository=repo)
    catalog.trash(project["project_id"])
    original = git(repo, "rev-parse", "HEAD")
    store = EngineStore(project["root"])
    atomic_json(
        store.base / "source-update.json",
        {
            "version": 1,
            "source": str(repo),
            "revision": revision,
            "previous_head": original,
            "status": "prepared",
        },
    )
    git(repo, "fetch", "origin", "main")
    git(repo, "merge", "--ff-only", revision)
    result = catalog.restore(project["project_id"], strategy="maintain")
    assert result["analysis_incomplete"] and result["source_updated"]
    assert catalog.list() == []
