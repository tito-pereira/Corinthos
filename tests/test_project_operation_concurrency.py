# SPDX-License-Identifier: MPL-2.0
from concurrent.futures import CancelledError, ThreadPoolExecutor
from pathlib import Path
from threading import Event
from uuid import uuid4

import pytest

from corinthos import lifecycle
from corinthos.errors import ConflictError
from corinthos.filesystem import atomic_json
from corinthos.projects import ProjectCatalog
from corinthos.repositories import configure_repository


def test_restore_reserves_its_slot_without_blocking_other_projects(tmp_path, monkeypatch):
    catalog = ProjectCatalog(tmp_path / "home")
    retained = catalog.create("Retained")
    catalog.trash(retained["project_id"])
    entered, release = Event(), Event()
    inspect = lifecycle.inspect_restore

    def paused(*args, **kwargs):
        value = inspect(*args, **kwargs)
        entered.set()
        assert release.wait(10)
        return value

    monkeypatch.setattr(lifecycle, "inspect_restore", paused)
    with ThreadPoolExecutor(max_workers=3) as workers:
        restore = workers.submit(catalog.restore, retained["project_id"], atlas_slot=0)
        try:
            assert entered.wait(5)
            snapshot = workers.submit(catalog.atlas).result(timeout=2)
            assert snapshot["reserved_slots"] == [0]
            assert snapshot["projects"] == []
            created = workers.submit(catalog.create, "Independent", atlas_slot=1).result(timeout=2)
            assert created["name"] == "Independent"
            with pytest.raises(ValueError, match="occupied"):
                catalog.create("Conflict", atlas_slot=0)
        finally:
            release.set()
        assert restore.result(timeout=5)["project"]["project_id"] == retained["project_id"]
    assert catalog.atlas()["reserved_slots"] == []


def test_independent_imports_create_and_restore_finish_out_of_order(tmp_path):
    catalog = ProjectCatalog(tmp_path / "home")
    retained = catalog.create("Retained")
    catalog.trash(retained["project_id"])
    sources = [tmp_path / name for name in ("First", "Second")]
    for source in sources:
        source.mkdir()
    entered = [Event(), Event()]
    release = [Event(), Event()]

    def analyzer(index):
        def analyze(project):
            entered[index].set()
            assert release[index].wait(15)
            return {"ANALYSIS.md": f"Analysis {index}"}

        return analyze

    with ThreadPoolExecutor(max_workers=4) as workers:
        first = workers.submit(
            catalog.import_project, sources[0], analyzer=analyzer(0), atlas_slot=0
        )
        second = workers.submit(
            catalog.import_project, sources[1], analyzer=analyzer(1), atlas_slot=1
        )
        try:
            assert all(event.wait(5) for event in entered)
            created = workers.submit(catalog.create, "Independent", atlas_slot=2).result(timeout=3)
            restored = workers.submit(catalog.restore, retained["project_id"], atlas_slot=3).result(
                timeout=3
            )
            assert created["name"] == "Independent"
            assert restored["project"]["project_id"] == retained["project_id"]
            with pytest.raises(ConflictError, match="active project operation"):
                catalog.create("First")
            release[1].set()
            assert second.result(timeout=3)["status"] == "ready"
            assert not first.done()
            assert len(catalog.atlas()["projects"]) == 4
        finally:
            for event in release:
                event.set()
        assert first.result(timeout=3)["status"] == "ready"


def test_repository_relink_cannot_bypass_an_admitted_project_operation(tmp_path):
    catalog = ProjectCatalog(tmp_path / "home")
    source, replacement = tmp_path / "source", tmp_path / "replacement"
    source.mkdir()
    replacement.mkdir()
    project = catalog.create("Bound", repository=source)
    with catalog._operation(project["project_id"], source):
        with pytest.raises(ConflictError, match="active project operation"):
            configure_repository(project["root"], "repo_collaborator", replacement)
        assert catalog.get(project["project_id"])["repository"] == str(source)


def test_discard_preserves_an_import_with_an_admitted_retry(tmp_path):
    catalog = ProjectCatalog(tmp_path / "home")
    source = tmp_path / "source"
    source.mkdir()
    failed = catalog.import_project(source, analyzer=lambda _: {})
    assert failed["status"] == "failed"
    with catalog._operation(failed["project_id"], source):
        with pytest.raises(ConflictError, match="active project operation"):
            catalog.discard_import(failed["project_id"])
        assert catalog.get(failed["project_id"])["status"] == "failed"


@pytest.mark.parametrize("boundary", ["staging", "analysis"])
def test_update_restore_keeps_catalog_responsive_and_source_exclusive(
    tmp_path, monkeypatch, boundary
):
    from test_project_lifecycle import analysis, remote_source

    source, _, _ = remote_source(tmp_path, monkeypatch)
    catalog = ProjectCatalog(tmp_path / "home")
    retained = catalog.create("Retained", repository=source)
    unrelated = catalog.create("Unrelated")
    catalog.trash(retained["project_id"])
    entered, release = Event(), Event()
    stage_main = lifecycle._stage_main

    def pause():
        entered.set()
        assert release.wait(15)

    def staged(*args, **kwargs):
        if boundary == "staging":
            pause()
        return stage_main(*args, **kwargs)

    def analyze(project):
        if boundary == "analysis":
            pause()
        return analysis(project)

    monkeypatch.setattr(lifecycle, "_stage_main", staged)
    with ThreadPoolExecutor(max_workers=3) as workers:
        restored = workers.submit(
            catalog.restore,
            retained["project_id"],
            strategy="update",
            analyzer=analyze,
            atlas_slot=0,
        )
        try:
            assert entered.wait(10)
            assert workers.submit(catalog.atlas).result(timeout=2)["reserved_slots"] == [0]
            assert (
                workers.submit(catalog.create, "Parallel", atlas_slot=2).result(timeout=3)["name"]
                == "Parallel"
            )
            for target in (source, source / ".git"):
                with pytest.raises((ConflictError, ValueError), match="source tree|Trash"):
                    catalog.import_project(target, name="Conflicting", repository_mode="no_repo")
                with pytest.raises(ConflictError, match="source tree"):
                    configure_repository(unrelated["root"], "repo_collaborator", target)
            with pytest.raises(ConflictError):
                catalog.restore(retained["project_id"])
        finally:
            release.set()
        assert restored.result(timeout=10)["project"]["project_id"] == retained["project_id"]
    assert catalog.atlas()["reserved_slots"] == []


def test_dead_reservation_releases_its_slot_but_retains_source_until_recovery(
    tmp_path, monkeypatch
):
    catalog = ProjectCatalog(tmp_path / "home")
    source = tmp_path / "source"
    source.mkdir()
    retained = catalog.create("Retained", repository=source)
    other = catalog.create("Other")
    catalog.trash(retained["project_id"])
    owner = uuid4().hex
    journal = Path(retained["root"]) / "agents/state/source-update.json"
    atomic_json(journal, {"status": "prepared"})
    with catalog._connect() as db:
        db.execute(
            "INSERT INTO project_operation_reservations VALUES(?,?,?,?,?)",
            (owner, retained["project_id"], str(source), 0, None),
        )
    assert catalog.atlas()["reserved_slots"] == []
    with pytest.raises(ConflictError, match="source tree"):
        configure_repository(other["root"], "repo_collaborator", source)
    entered, release = Event(), Event()

    def recover(*_):
        entered.set()
        assert release.wait(10)
        atomic_json(journal, {"status": "aborted"})

    monkeypatch.setattr(lifecycle, "_recover_update", recover)
    with ThreadPoolExecutor(max_workers=2) as workers:
        restored = workers.submit(catalog.restore, retained["project_id"], atlas_slot=0)
        try:
            assert entered.wait(5)
            with pytest.raises((ConflictError, ValueError), match="source tree|Trash"):
                catalog.import_project(source, name="Conflicting", repository_mode="no_repo")
            with pytest.raises(ConflictError, match="source tree"):
                configure_repository(other["root"], "repo_collaborator", source)
            assert workers.submit(catalog.atlas).result(timeout=2)["reserved_slots"] == [0]
        finally:
            release.set()
        assert restored.result(timeout=5)["project"]["project_id"] == retained["project_id"]
    assert catalog.atlas()["reserved_slots"] == []


@pytest.mark.parametrize("contents", ["[]", "{invalid"])
def test_damaged_recovery_journal_blocks_its_source_without_blocking_atlas(tmp_path, contents):
    catalog = ProjectCatalog(tmp_path / "home")
    source = tmp_path / "source"
    source.mkdir()
    retained = catalog.create("Retained", repository=source)
    other = catalog.create("Other")
    catalog.trash(retained["project_id"])
    journal = Path(retained["root"]) / "agents/state/source-update.json"
    journal.write_text(contents, encoding="utf-8")
    with catalog._connect() as db:
        db.execute(
            "INSERT INTO project_operation_reservations VALUES(?,?,?,?,?)",
            (uuid4().hex, retained["project_id"], str(source), 0, None),
        )
    assert catalog.atlas()["reserved_slots"] == []
    assert catalog.create("Independent")["name"] == "Independent"
    with pytest.raises(ConflictError, match="source tree"):
        configure_repository(other["root"], "repo_collaborator", source)


@pytest.mark.parametrize("partial_cleanup", [False, True])
def test_unfinished_checkout_cleanup_stays_in_trash_until_restore_retry(
    tmp_path, monkeypatch, partial_cleanup
):
    from test_project_lifecycle import analysis, git, remote_source

    source, _, revision = remote_source(tmp_path, monkeypatch)
    catalog = ProjectCatalog(tmp_path / "home")
    retained = catalog.create("Retained", repository=source)
    other = catalog.create("Other")
    catalog.trash(retained["project_id"])
    context = Path(retained["root"]) / "context/PROJECT.md"
    context.write_text("Authored description", encoding="utf-8")
    (source / "local-only.txt").write_text("Retained in previous checkout", encoding="utf-8")
    remove = lifecycle._remove

    def locked_previous(path):
        if Path(path).name.startswith(".corinthos-previous-"):
            if partial_cleanup:
                remove(Path(path) / ".git")
            raise OSError("Previous checkout is open")
        return remove(path)

    monkeypatch.setattr(lifecycle, "_remove", locked_previous)
    with pytest.raises(ConflictError, match="cleanup|recovery"):
        catalog.restore(retained["project_id"], strategy="update", analyzer=analysis, atlas_slot=0)
    assert catalog.get(retained["project_id"], include_trashed=True)["lifecycle"] == "trashed"
    assert git(source, "rev-parse", "HEAD") == revision
    assert context.read_text(encoding="utf-8") == "Authored description"
    assert catalog.atlas()["reserved_slots"] == []
    assert catalog.create("Independent", atlas_slot=0)["name"] == "Independent"
    with pytest.raises(ConflictError, match="source tree"):
        configure_repository(other["root"], "repo_collaborator", source)
    previous = list(source.parent.glob(".corinthos-previous-*"))
    assert len(previous) == 1
    assert (previous[0] / "local-only.txt").read_text(
        encoding="utf-8"
    ) == "Retained in previous checkout"
    monkeypatch.setattr(lifecycle, "_remove", remove)
    restored = catalog.restore(retained["project_id"], atlas_slot=2)
    assert restored["project"]["lifecycle"] == "active"
    assert not previous[0].exists()


@pytest.mark.parametrize("failure", [ValueError("Unavailable"), CancelledError("Cancelled")])
def test_failed_restore_releases_only_its_reservation(tmp_path, monkeypatch, failure):
    catalog = ProjectCatalog(tmp_path / "home")
    first = catalog.create("First")
    second = catalog.create("Second")
    catalog.trash(first["project_id"])
    catalog.trash(second["project_id"])
    inspect = lifecycle.inspect_restore

    def failing(catalog_, identity, *args, **kwargs):
        if identity == first["project_id"]:
            raise failure
        return inspect(catalog_, identity, *args, **kwargs)

    monkeypatch.setattr(lifecycle, "inspect_restore", failing)
    with catalog._operation(
        second["project_id"], second["repository"], atlas_slot=1, reserve_slot=True
    ):
        with pytest.raises(type(failure), match=str(failure)):
            catalog.restore(first["project_id"], atlas_slot=0)
        assert catalog.atlas()["reserved_slots"] == [1]
    assert catalog.atlas()["reserved_slots"] == []


def test_reservations_unlock_the_next_ring_and_respect_capacity(tmp_path):
    from test_atlas_catalog import seed

    catalog = ProjectCatalog(tmp_path / "home")
    retained = catalog.create("Retained")
    catalog.trash(retained["project_id"])
    seed(catalog, 7)
    with catalog._operation(
        retained["project_id"], retained["repository"], atlas_slot=7, reserve_slot=True
    ):
        added = catalog.create("Next ring", atlas_slot=8)
        assert (
            next(
                row
                for row in catalog.atlas()["projects"]
                if row["project_id"] == added["project_id"]
            )["atlas_slot"]
            == 8
        )
        seed(catalog, 39)
        with pytest.raises(ValueError, match="48"):
            catalog.create("Full")
