# SPDX-License-Identifier: MPL-2.0
import json
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from corinthos import gui
from corinthos.application import service
from corinthos.projects import ProjectCatalog
from corinthos.user_state import update_state


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    monkeypatch.setenv("CORINTHOS_HOME", str(tmp_path / "Corinthos"))
    return ProjectCatalog()


def seed(catalog, count):
    # Pre-Atlas catalogs may contain unavailable projects and more than 48 records.
    with catalog._connect() as db:
        for index in range(count):
            identity = str(uuid4())
            db.execute(
                "INSERT INTO projects VALUES(?,?,?,?)",
                (identity, str(catalog.directory / identity), f"Existing {index}", "2026-12-01"),
            )


def slots(catalog):
    return {project["project_id"]: project["atlas_slot"] for project in catalog.atlas()["projects"]}


def recents(projects):
    update_state(
        "recent-projects.json",
        {"version": 1, "projects": []},
        lambda _: {"version": 1, "projects": projects},
    )


def test_selected_cell_survives_recency_changes_and_unavailable_projects(catalog):
    first = catalog.create("First", atlas_slot=6)
    second = catalog.create("Second", atlas_slot=2)
    recents([second, first])
    assert slots(catalog) == {first["project_id"]: 6, second["project_id"]: 2}
    (Path(first["root"]) / "agents/state/project.json").unlink()
    value = catalog.atlas()
    unavailable = next(p for p in value["projects"] if p["project_id"] == first["project_id"])
    assert unavailable["atlas_slot"] == 6 and not unavailable["available"]


@pytest.mark.parametrize("count,slot", [(0, 7), (8, 23), (24, 47)])
def test_next_ring_accepts_selected_cell_after_previous_ring_is_full(catalog, count, slot):
    seed(catalog, count)
    project = catalog.create("New", atlas_slot=slot)
    assert slots(catalog)[project["project_id"]] == slot


@pytest.mark.parametrize("count,slot", [(0, 8), (7, 8), (8, 24), (23, 24)])
def test_locked_rings_reject_new_projects_before_provisioning(catalog, count, slot, monkeypatch):
    seed(catalog, count)
    monkeypatch.setattr(catalog, "_ensure", lambda *a, **k: pytest.fail("Project was provisioned"))
    with pytest.raises(ValueError, match="ring"):
        catalog.create("Locked", atlas_slot=slot)
    assert len(catalog._rows()) == count


def test_occupied_cell_and_capacity_do_not_create_project_data(catalog, monkeypatch):
    first = catalog.create("First", atlas_slot=0)
    monkeypatch.setattr(catalog, "_ensure", lambda *a, **k: pytest.fail("Project was provisioned"))
    with pytest.raises(ValueError, match="occupied"):
        catalog.create("Second", atlas_slot=0)
    seed(catalog, 47)
    with pytest.raises(ValueError, match="48"):
        catalog.create("Full")
    assert len(catalog._rows()) == 48
    assert Path(first["root"]).exists()


@pytest.mark.parametrize("slot", [True, -1, 48, 1.5, "1"])
def test_invalid_cell_values_are_rejected(catalog, slot):
    with pytest.raises(ValueError, match="slot"):
        catalog.create("Invalid", atlas_slot=slot)
    assert not catalog._rows()


def test_same_cell_race_creates_only_one_project(catalog):
    def create(name):
        try:
            return catalog.create(name, atlas_slot=3)
        except ValueError as error:
            return str(error)

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(create, ["First", "Second"]))
    assert len([result for result in results if isinstance(result, dict)]) == 1
    assert len(catalog._rows()) == 1
    assert list(slots(catalog).values()) == [3]


def test_capacity_preserves_existing_projects_and_idempotent_creation(catalog):
    first = catalog.create("First", atlas_slot=4)
    seed(catalog, 49)
    value = catalog.atlas()
    assert len(value["projects"]) == 50 and value["capacity"] == 48
    assert sum(p["atlas_slot"] is None for p in value["projects"]) == 2
    assert catalog.create("First", atlas_slot=1)["project_id"] == first["project_id"]
    assert slots(catalog)[first["project_id"]] == 4
    with pytest.raises(ValueError, match="48"):
        catalog.create("New")


def test_gui_atlas_exposes_all_projects_and_preserves_known_legacy(catalog, tmp_path):
    from corinthos import workspace

    seed(catalog, 12)
    legacy = workspace.initialize(tmp_path / "legacy")
    recents([legacy])
    value = gui.atlas()
    assert len(value["projects"]) == 13
    project = next(p for p in value["projects"] if p["project_id"] == legacy["project_id"])
    assert project["available"] and project["atlas_slot"] is not None
    assert len(gui.projects()["projects"]) == 10


def test_atlas_previews_valid_unicode_description_without_changing_project(catalog):
    description = "\U0001f600" * 4000
    created = catalog.create("Unicode project", description)
    page = gui.atlas()
    assert len(json.dumps(page).encode()) <= 48000
    assert len(page["projects"]) == 1
    view = page["projects"][0]
    assert view["project_id"] == created["project_id"]
    assert view["description_truncated"] is True
    assert description.startswith(view["description"])
    assert catalog.get(created["project_id"])["description"] == description


def test_legacy_projects_and_cells_survive_recents_churn_and_missing_sources(catalog, tmp_path):
    legacy = [
        {
            "project_id": str(uuid4()),
            "root": str(tmp_path / f"Legacy {index}"),
            "name": f"Legacy {index}",
            "workspace_format": 1,
        }
        for index in range(12)
    ]
    recents(legacy)
    before = slots(catalog)
    assert len(before) == 12
    recents(list(reversed(legacy[2:])))
    assert slots(catalog) == before
    recents([])
    after = catalog.atlas()
    assert slots(catalog) == before
    assert {project["root"] for project in after["projects"]} == {
        project["root"] for project in legacy
    }
    assert not any(project["available"] for project in after["projects"])


def test_gui_create_and_recoverable_import_keep_the_chosen_cell(
    catalog, tmp_path, monkeypatch, eligible_provider
):
    eligible_provider()
    monkeypatch.setattr(gui, "_launch_operation", lambda _: None)
    operation = gui.create("Created", "Owner intent", atlas_slot=5)
    gui.perform(operation["operation_id"])
    result = gui.operation_get(operation["operation_id"])
    assert result["status"] == "SUCCEEDED", result
    assert slots(catalog)[result["project"]["project_id"]] == 5

    def fail(*args, **kwargs):
        raise RuntimeError("Analysis unavailable")

    monkeypatch.setattr("corinthos.analysis.analyze_project", fail)
    with tempfile.TemporaryDirectory(prefix="corinthos-atlas-import-") as temporary:
        source = Path(temporary) / "Imported"
        source.mkdir()
        started = gui.import_selected(str(source), "User purpose", atlas_slot=1)["operation"]
        gui.perform(started["operation_id"])
        failed = gui.operation_get(started["operation_id"])
        assert failed["status"] == "FAILED" and failed["project"]
        identity = failed["project"]["project_id"]
        assert slots(catalog)[identity] == 1
        monkeypatch.setattr(
            "corinthos.analysis.analyze_project",
            lambda *a, **k: {"ANALYSIS.md": "Technical context"},
        )
        retry = gui.import_selected(
            failed["project"]["root"], action="retry", project=failed["project"]
        )["operation"]
        gui.perform(retry["operation_id"])
        assert gui.operation_get(retry["operation_id"])["status"] == "SUCCEEDED"
        assert slots(catalog)[identity] == 1


def test_atlas_rpc_keeps_existing_paid_access_requirement(catalog):
    result = service.invoke("gui.atlas", {})
    assert result["ok"] is False and "Provider verification required" in result["error"]


def test_gui_atlas_pages_large_metadata_without_hiding_projects(catalog, monkeypatch):
    projects = [
        {
            "project_id": str(UUID(int=index + 1)),
            "root": str(catalog.directory / ("Long project path " * 20) / str(index)),
            "name": f"Project {index}",
            "description": "Project intent " + "\U0001f600" * 2000,
            "workspace_format": 1,
            "atlas_slot": index if index < 48 else None,
        }
        for index in range(50)
    ]
    by_root = {project["root"]: project for project in projects}
    monkeypatch.setattr(
        ProjectCatalog,
        "atlas",
        lambda _: {
            "projects": projects,
            "base": str(catalog.directory),
            "capacity": 48,
            "reserved_slots": [],
        },
    )
    monkeypatch.setattr(gui, "project_ref", lambda root: by_root[root])
    cursor, revision, seen, pages = 0, None, [], 0
    while True:
        page = gui.atlas(cursor=cursor, revision=revision)
        assert len(json.dumps(page).encode()) <= 48000
        assert page["total"] == 50
        seen.extend(project["project_id"] for project in page["projects"])
        pages += 1
        if page["next_cursor"] is None:
            break
        assert page["next_cursor"] > cursor
        cursor = page["next_cursor"]
        revision = page["revision"]
    assert pages > 1
    assert seen == [project["project_id"] for project in projects]
    assert len(set(seen)) == 50


def test_corrupt_project_database_preserves_its_tile_and_other_projects(catalog):
    broken = catalog.create("Broken", atlas_slot=2)
    healthy = catalog.create("Healthy", atlas_slot=5)
    database = Path(broken["root"]) / "agents/state/application.sqlite3"
    corruption = b"This is not a SQLite database."
    database.write_bytes(corruption)

    page = gui.atlas()
    projects = {project["project_id"]: project for project in page["projects"]}
    assert projects[broken["project_id"]]["available"] is False
    assert projects[broken["project_id"]]["atlas_slot"] == 2
    assert projects[healthy["project_id"]]["available"] is True
    assert projects[healthy["project_id"]]["atlas_slot"] == 5
    assert database.read_bytes() == corruption


def test_project_database_corruption_after_catalog_snapshot_is_unavailable(catalog, monkeypatch):
    created = catalog.create("Race", atlas_slot=3)
    snapshot = catalog.atlas()
    monkeypatch.setattr(ProjectCatalog, "atlas", lambda _: snapshot)

    def corrupt_read(root):
        raise sqlite3.DatabaseError("file is not a database")

    monkeypatch.setattr(gui, "project_ref", corrupt_read)
    page = gui.atlas()
    assert page["projects"][0]["project_id"] == created["project_id"]
    assert page["projects"][0]["available"] is False
    assert page["projects"][0]["atlas_slot"] == 3


def test_changed_catalog_rejects_stale_page_offsets(catalog, monkeypatch):
    projects = [
        {
            "project_id": str(UUID(int=index + 1)),
            "root": str(catalog.directory / str(index)),
            "name": f"Project {index}",
            "description": "\U0001f600" * 512,
            "workspace_format": 1,
            "atlas_slot": index,
        }
        for index in range(24)
    ]
    by_root = {project["root"]: project for project in projects}
    monkeypatch.setattr(
        ProjectCatalog,
        "atlas",
        lambda _: {
            "projects": projects.copy(),
            "base": str(catalog.directory),
            "capacity": 48,
            "reserved_slots": [],
        },
    )
    monkeypatch.setattr(gui, "project_ref", lambda root: by_root[root])
    first = gui.atlas()
    assert first["next_cursor"] is not None
    projects.pop(0)
    changed = gui.atlas(cursor=first["next_cursor"], revision=first.get("revision"))
    assert changed["changed"] is True
    assert changed["projects"] == [] and changed["next_cursor"] is None
    assert changed["revision"] != first["revision"]


def test_missing_revision_cannot_read_a_later_page(catalog):
    catalog.create("First")
    page = gui.atlas(cursor=1)
    assert page["changed"] is True
    assert page["projects"] == []


def test_catalog_deletion_reports_revision_change_before_cursor_upper_bound(catalog):
    created = catalog.create("Removed by another operation")
    initial = gui.atlas()
    with catalog._connect() as db:
        db.execute("DELETE FROM projects WHERE project_id=?", (created["project_id"],))
    page = gui.atlas(cursor=initial["total"], revision=initial["revision"])
    assert page["changed"] is True
    assert page["projects"] == [] and page["total"] == 0
