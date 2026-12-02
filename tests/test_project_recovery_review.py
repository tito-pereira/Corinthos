# SPDX-License-Identifier: MPL-2.0
import sqlite3
from contextlib import contextmanager
from pathlib import Path

import pytest

from corinthos import projects
from corinthos.engine.store import EngineStore
from corinthos.filesystem import atomic_json
from corinthos.projects import ProjectCatalog


def test_import_job_failure_does_not_publish_an_unrecoverable_job_identity(tmp_path):
    repository = tmp_path / "repository"
    repository.mkdir()
    catalog = ProjectCatalog(tmp_path / "Corinthos")
    project = catalog.create("Example", repository=repository)
    store = EngineStore(project["root"])
    with store.connect() as db:
        db.execute(
            "CREATE TRIGGER interrupt_job BEFORE INSERT ON project_import_jobs "
            "BEGIN SELECT RAISE(ABORT, 'simulated job write failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError, match="simulated job"):
        catalog.retry_import(project["project_id"], analyzer=lambda _: {"ANALYSIS.md": "Ready"})
    with store.connect() as db:
        db.execute("DROP TRIGGER interrupt_job")
    resumed = catalog.retry_import(
        project["project_id"], analyzer=lambda _: {"ANALYSIS.md": "Ready"}
    )
    assert resumed["status"] == "ready"


def test_discard_retains_initial_user_description_and_database(tmp_path):
    repository = tmp_path / "repository"
    repository.mkdir()
    catalog = ProjectCatalog(tmp_path / "Corinthos")
    failed = catalog.import_project(repository, description="Owner's only project description")
    root = Path(failed["root"])
    store = EngineStore(root)
    catalog.discard_import(failed["project_id"])
    assert "Owner's only project description" in (root / "context/PROJECT.md").read_text()
    with store.connect() as db:
        assert db.execute("SELECT value FROM engine_meta WHERE key='description'").fetchone()[
            0
        ] == ("Owner's only project description")
    assert catalog.list() == []
    assert repository.is_dir()


@pytest.mark.parametrize("failure_point", ["migration_metadata", "catalog_committed"])
def test_migration_retry_recognizes_its_own_interrupted_registration(
    tmp_path, monkeypatch, failure_point
):
    root = tmp_path / "legacy"
    (root / "repo").mkdir(parents=True)
    legacy = EngineStore.initialize(root)
    idea = legacy.add("idea", title="Retain this idea")
    catalog = ProjectCatalog(tmp_path / "Corinthos")
    original_metadata = projects._set_metadata
    original_connect = catalog._connect
    interrupted = False

    def fail_metadata(store, **values):
        nonlocal interrupted
        if failure_point == "migration_metadata" and "migrated_from" in values and not interrupted:
            interrupted = True
            raise OSError("simulated registration interruption")
        return original_metadata(store, **values)

    @contextmanager
    def fail_after_catalog_commit():
        nonlocal interrupted
        with original_connect() as db:
            yield db
            changed = db.total_changes
        if failure_point == "catalog_committed" and changed and not interrupted:
            interrupted = True
            raise OSError("simulated registration interruption")

    monkeypatch.setattr(projects, "_set_metadata", fail_metadata)
    monkeypatch.setattr(catalog, "_connect", fail_after_catalog_commit)
    with pytest.raises(OSError, match="registration interruption"):
        catalog.migrate(root)
    assert interrupted
    resumed = catalog.migrate(root)
    target = EngineStore(resumed["root"])
    assert resumed["status"] == "ready"
    assert resumed["project_id"] == legacy.project_id
    assert target.get("idea", idea["id"])["title"] == "Retain this idea"
    assert legacy.get("idea", idea["id"])["title"] == "Retain this idea"


def test_migration_does_not_claim_a_destination_from_another_source(tmp_path):
    root = tmp_path / "legacy"
    (root / "repo").mkdir(parents=True)
    legacy = EngineStore.initialize(root)
    catalog = ProjectCatalog(tmp_path / "Corinthos")
    destination = catalog.directory / legacy.project_id
    destination.mkdir(parents=True)
    retained = destination / "personal.md"
    retained.write_text("Preserve this other destination")
    atomic_json(
        catalog.home / "state/migrations" / (legacy.project_id + ".json"),
        {
            "version": 1,
            "project_id": legacy.project_id,
            "source": str(tmp_path / "another-legacy-project"),
            "repository": str(root / "repo"),
            "destination": str(destination),
        },
    )
    with pytest.raises(ValueError, match="destination already exists"):
        catalog.migrate(root)
    assert retained.read_text() == "Preserve this other destination"
    assert catalog.list() == []
