# SPDX-License-Identifier: MPL-2.0
import tempfile
from pathlib import Path

import pytest

from corinthos import gui
from corinthos.analysis import analyze_project
from corinthos.errors import ConflictError, IntegrityError
from corinthos.filesystem import atomic_json
from corinthos.projects import ProjectCatalog


@pytest.fixture
def catalog(tmp_path, monkeypatch, eligible_provider):
    monkeypatch.setenv("CORINTHOS_HOME", str(tmp_path / "home"))
    eligible_provider()
    monkeypatch.setattr(gui, "_launch_operation", lambda _: None)
    return ProjectCatalog()


@pytest.fixture
def source():
    with tempfile.TemporaryDirectory(prefix="corinthos-progress-source-") as temporary:
        root = Path(temporary)
        (root / "example.py").write_text("def example():\n    return 1\n", encoding="utf-8")
        yield root


def test_import_exposes_actual_milestones_and_only_finishes_after_publication(
    catalog, source, monkeypatch
):
    observed = []
    change = gui._change_op

    def observe(identity, **changes):
        value = change(identity, **changes)
        visible = gui._view_op(value)
        observed.append(visible)
        if visible["progress_percent"] == 100:
            assert visible["status"] == "SUCCEEDED"
            ready = catalog.get(visible["project"]["project_id"])
            assert ready["status"] == "ready"
            assert (
                "Static technical findings"
                in (Path(ready["root"]) / "context/ANALYSIS.md").read_text()
            )
        return value

    monkeypatch.setattr(gui, "_change_op", observe)
    operation = gui.import_selected(str(source), "Owner purpose")["operation"]
    assert operation["progress_percent"] == 0
    gui.perform(operation["operation_id"])
    final = gui.operation_get(operation["operation_id"])
    assert final["status"] == "SUCCEEDED", final
    percentages = [value["progress_percent"] for value in observed]
    assert percentages == sorted(percentages)
    assert {20, 30, 45, 60, 80, 85, 90, 95, 100} <= set(percentages)
    assert all(value["progress_percent"] < 100 for value in observed[:-1])
    assert final["progress_percent"] == 100


@pytest.mark.parametrize("cancelled", [False, True])
def test_failed_or_cancelled_import_retains_last_actual_progress(
    catalog, source, monkeypatch, cancelled
):
    operation = gui.import_selected(str(source), "Owner purpose")["operation"]

    def interrupted(project, provider=None, *, progress, **kwargs):
        progress("Analyzing project", 60)
        progress("Earlier analysis milestone", 40)
        if cancelled:
            gui.operation_cancel(operation["operation_id"])
            progress("Checking analysis", 80)
        raise RuntimeError("Analysis is unavailable")

    monkeypatch.setattr("corinthos.analysis.analyze_project", interrupted)
    gui.perform(operation["operation_id"])
    final = gui.operation_get(operation["operation_id"])
    assert final["status"] == ("CANCELLED" if cancelled else "FAILED"), final
    assert final["progress_percent"] == 60
    assert final["project"]["status"] == "failed"
    assert final["project"]["import_error"]
    assert final["project"]["project_id"] == catalog.list()[0]["project_id"]
    assert "Owner purpose" in (Path(final["project"]["root"]) / "context/PROJECT.md").read_text()


def test_old_import_operation_without_percentage_stays_readable(catalog, source):
    operation = gui.import_selected(str(source))["operation"]
    identity = operation["operation_id"]
    stored = gui._read_op(identity)
    stored.pop("progress_percent", None)
    atomic_json(gui._op_path(identity), stored)
    visible = gui.operation_get(identity)
    assert visible["status"] == "STARTING"
    assert "progress_percent" not in visible


@pytest.mark.parametrize("percentage", [-1, 101, True, 12.5, "20", 100])
def test_import_rejects_invalid_or_premature_percentage(catalog, source, percentage):
    operation = gui.import_selected(str(source))["operation"]
    identity = operation["operation_id"]
    stored = gui._read_op(identity)
    stored["progress_percent"] = percentage
    atomic_json(gui._op_path(identity), stored)
    with pytest.raises(IntegrityError, match="GUI operation"):
        gui.operation_get(identity)


def test_catalog_progress_preserves_the_injected_analyzer_contract(tmp_path, source):
    catalog = ProjectCatalog(tmp_path / "catalog")
    milestones = []
    received = []

    def analyzer(project):
        received.append(project["project_id"])
        return {"ANALYSIS.md": "Source-bound findings"}

    imported = catalog.import_project(
        source,
        description="Owner purpose",
        analyzer=analyzer,
        progress=lambda phase, percentage: milestones.append((phase, percentage)),
    )
    assert imported["status"] == "ready", imported
    assert received == [imported["project_id"]]
    assert [percentage for _, percentage in milestones] == [20, 90, 95]
    assert "Source-bound findings" in (Path(imported["root"]) / "context/ANALYSIS.md").read_text()


def test_cached_analysis_reports_reuse_without_provider_progress(tmp_path, source):
    project = ProjectCatalog(tmp_path / "catalog").create("Example", repository=source)
    first = []
    analyze_project(project, progress=lambda phase, percentage: first.append(percentage))
    assert {20, 30, 45, 60, 80, 85} <= set(first)
    repeated = []
    result = analyze_project(
        project, progress=lambda phase, percentage: repeated.append(percentage)
    )
    assert result["metadata"]["reused"] is True
    assert repeated == [20, 30, 85]


@pytest.mark.parametrize("when", ["before-publication", "after-publication"])
def test_import_cancellation_has_one_publication_boundary(catalog, source, monkeypatch, when):
    operation = gui.import_selected(str(source), "Owner purpose")["operation"]
    identity = operation["operation_id"]
    change = gui._change_op
    rejected = []

    def observe(operation_id, **changes):
        if when == "before-publication" and changes.get("progress_percent") == 90:
            gui.operation_cancel(operation_id)
        value = change(operation_id, **changes)
        if when == "after-publication" and changes.get("progress_percent") == 95:
            try:
                gui.operation_cancel(operation_id)
            except ConflictError:
                rejected.append(True)
        return value

    monkeypatch.setattr(gui, "_change_op", observe)
    gui.perform(identity)
    final = gui.operation_get(identity)
    project = catalog.get(final["project"]["project_id"])
    report = (Path(project["root"]) / "context/ANALYSIS.md").read_text()
    if when == "before-publication":
        assert final["status"] == "CANCELLED"
        assert final["progress_percent"] < 90
        assert project["status"] == "failed"
        assert "Static technical findings" not in report
    else:
        assert rejected == [True]
        assert final["status"] == "SUCCEEDED"
        assert final["progress_percent"] == 100
        assert project["status"] == "ready"
        assert "Static technical findings" in report
