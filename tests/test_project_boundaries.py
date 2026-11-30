# SPDX-License-Identifier: MPL-2.0
import os

import pytest

from corinthos.engine.store import EngineStore
from corinthos.projects import ProjectCatalog


def test_repositories_and_worktrees_cannot_target_installed_engine(tmp_path, monkeypatch):
    local = tmp_path / "local"
    protected = local / "Programs/Corinthos/engine"
    protected.mkdir(parents=True)
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    catalog = ProjectCatalog(tmp_path / "data")
    with pytest.raises(ValueError, match="engine"):
        catalog.create("Invalid", repository=protected)
    repo = tmp_path / "source"
    repo.mkdir()
    project = catalog.create("Valid", repository=repo)
    store = EngineStore(project["root"])
    idea = store.add("idea", title="Test")
    with pytest.raises(ValueError, match="engine"):
        store.add("group", title="Invalid", idea_id=idea["id"], worktree=str(protected))


def test_dotdot_cannot_bypass_engine_boundary_and_engine_cannot_be_data_home(tmp_path, monkeypatch):
    local = tmp_path / "local"
    protected = local / "Programs/Corinthos/engine"
    protected.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    catalog = ProjectCatalog(tmp_path / "data")
    with pytest.raises(ValueError, match="engine"):
        catalog.create("Invalid", repository=outside / ".." / "local/Programs/Corinthos/engine")
    with pytest.raises(ValueError, match="engine"):
        ProjectCatalog(protected)
    with pytest.raises(ValueError, match="engine"):
        EngineStore.initialize(protected)
    assert not (protected / "state").exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows path casing")
def test_reimport_reuses_identity_for_windows_repository_casing(tmp_path):
    repo = tmp_path / "source"
    repo.mkdir()
    catalog = ProjectCatalog(tmp_path / "data")
    first = catalog.import_project(repo, analyzer=lambda _: {"ANALYSIS.md": "Initial analysis"})
    second = catalog.import_project(str(repo).upper(), analyzer=lambda _: {"ANALYSIS.md": "Fresh"})
    assert first["project_id"] == second["project_id"]


def test_relink_interrupts_provider_requests_bound_to_old_repository(tmp_path):
    from corinthos.engine.workflow import CoreEngine

    repo_a, repo_b = tmp_path / "a", tmp_path / "b"
    repo_a.mkdir()
    repo_b.mkdir()
    (repo_a / "sample.py").write_text("def sample():\n    return 1\n")
    catalog = ProjectCatalog(tmp_path / "data")
    project = catalog.create("Example", repository=repo_a)
    store = EngineStore(project["root"])
    idea = store.add("idea", title="Goal")
    group = store.add("group", title="Group", idea_id=idea["id"], worktree=str(repo_a))
    task = store.add("task", title="Task", group_id=group["id"])
    with CoreEngine(project["root"]) as engine:
        request = engine.context("implement-feature", task_id=task["id"])
        catalog.relink(project["project_id"], repo_b)
        with pytest.raises(ValueError, match="cannot accept|repository|binding"):
            engine.result(request["request_id"], {"status": "success", "report": "Stale result"})


def test_repository_stays_outside_managed_application_data(tmp_path):
    catalog = ProjectCatalog(tmp_path / "data")
    with pytest.raises(ValueError, match="external"):
        catalog.create("Invalid", repository=catalog.home)
    with pytest.raises(ValueError, match="external"):
        catalog.create("Invalid", repository=tmp_path)
