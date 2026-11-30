# SPDX-License-Identifier: MPL-2.0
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
