# SPDX-License-Identifier: MPL-2.0
from pathlib import Path

import pytest

from corinthos.engine.store import EngineStore
from corinthos.projects import ProjectCatalog
from corinthos.repositories import configure_repository, provision_local_source, repository_snapshot
from corinthos.runtime import _files


def test_local_source_is_owned_git_and_does_not_copy_project_state(tmp_path):
    project = ProjectCatalog(tmp_path / "Corinthos").create("Local")
    root = Path(project["root"])
    local = provision_local_source(root)
    assert local == root / "agents/Repo Simulation"
    assert (local / ".git").is_dir()
    store = EngineStore(root)
    assert store.repository_mode == "no_repo"
    assert store.source_kind == "managed-local"
    assert store.repository == local
    assert store.source_root == local
    (local / "hello.py").write_text("hello = 1\n", encoding="utf-8")
    assert "repo/hello.py" in _files(root)
    assert not any(name.startswith("repo/agents/state") for name in _files(root))
    generation = repository_snapshot(root)["generation"]
    assert provision_local_source(root) == local
    assert repository_snapshot(root)["generation"] == generation


def test_arbitrary_internal_source_cannot_claim_managed_local_kind(tmp_path):
    catalog = ProjectCatalog(tmp_path / "Corinthos")
    project = catalog.create("Local")
    root = Path(project["root"])
    provision_local_source(root)
    foreign = Path(catalog.create("Other")["root"]) / "agents/Repo Simulation"
    assert foreign.is_dir()
    store = EngineStore(root)
    with store.connect() as db:
        db.execute("UPDATE engine_meta SET value=? WHERE key='repository'", (str(foreign),))
    with pytest.raises(ValueError, match="managed local source"):
        EngineStore(root)


def test_unowned_existing_source_contents_are_preserved(tmp_path):
    project = ProjectCatalog(tmp_path / "Corinthos").create("Local")
    root = Path(project["root"])
    local = root / "agents/Repo Simulation"
    valuable = local / "keep.txt"
    valuable.write_text("authored", encoding="utf-8")
    store = EngineStore(root)
    (store.base / "managed-source.json").unlink()
    with store.connect() as db:
        db.execute("UPDATE engine_meta SET value='' WHERE key='repository'")
        db.execute("UPDATE engine_meta SET value='external' WHERE key='source_kind'")
    with pytest.raises(ValueError, match="unowned"):
        provision_local_source(root)
    assert valuable.read_text(encoding="utf-8") == "authored"
    assert EngineStore(root).repository is None


def test_switching_an_external_project_to_empty_local_source_is_not_implicit(tmp_path):
    source = tmp_path / "external"
    source.mkdir()
    project = ProjectCatalog(tmp_path / "Corinthos").create("External", repository=source)
    with pytest.raises(ValueError, match="migration"):
        configure_repository(project["root"], "no_repo")
    assert EngineStore(project["root"]).repository == source
