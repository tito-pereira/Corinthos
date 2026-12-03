# SPDX-License-Identifier: MPL-2.0
import json

import pytest

from corinthos import cli, gui
from corinthos.application import service
from corinthos.engine.execution_context import ExecutionContext, new_id
from corinthos.engine.store import EngineStore
from corinthos.projects import ProjectCatalog


def test_default_project_list_keeps_recent_legacy_projects_but_explicit_home_is_scoped(
    tmp_path, monkeypatch, capsys, eligible_provider
):
    monkeypatch.setenv("CORINTHOS_HOME", str(tmp_path / "home"))
    eligible_provider()
    legacy = service.project_init(tmp_path / "legacy")
    managed = ProjectCatalog().create("Managed")
    assert cli.main(["project", "list"]) == 0
    listed = json.loads(capsys.readouterr().out)["projects"]
    assert {row["project_id"] for row in listed} == {
        legacy["project_id"],
        managed["project_id"],
    }
    assert cli.main(["project", "list", "--home", str(tmp_path / "home")]) == 0
    scoped = json.loads(capsys.readouterr().out)["projects"]
    assert [row["project_id"] for row in scoped] == [managed["project_id"]]


@pytest.mark.parametrize(
    "statuses,expected",
    [
        (["already-integrated"], True),
        (["integrated", "already-integrated"], True),
        (["integrated", "blocked"], False),
    ],
)
def test_run_get_recognizes_successful_candidate_outcomes(
    tmp_path, monkeypatch, statuses, expected
):
    monkeypatch.setenv("CORINTHOS_HOME", str(tmp_path / "home"))
    project = gui.project_ref(ProjectCatalog().create("Managed")["root"])
    store = EngineStore(project["root"])
    context = ExecutionContext(store.project_id, new_id(), str(store.root))
    store.new_run(context)
    store.finish_run(context.run_id, "success")
    with store.connect() as db:
        db.execute(
            "CREATE TABLE engine_integrations(run_id TEXT,status TEXT,evidence TEXT DEFAULT '{}')"
        )
        db.executemany(
            "INSERT INTO engine_integrations(run_id,status) VALUES(?,?)",
            [(context.run_id, status) for status in statuses],
        )
    result = gui.run_get(project, context.run_id)
    assert result["status"] == "SUCCEEDED"
    assert result["integrated"] is expected


def test_analysis_is_not_failed_codemaster_activity_and_empty_execution_remains_visible(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("CORINTHOS_HOME", str(tmp_path / "home"))
    repository = tmp_path / "repository"
    repository.mkdir()
    record = ProjectCatalog().create("Managed", repository=repository)
    project = gui.project_ref(record["root"])
    store = EngineStore(record["root"])
    analysis = ExecutionContext(store.project_id, new_id(), str(repository))
    store.new_run(analysis)
    store.finish_run(analysis.run_id, "prepared")
    with store.connect() as db:
        # Older stores did not label analysis purpose; retained requests still identify it.
        db.execute(
            "INSERT INTO engine_requests VALUES(?,?,?,?,?,?,?,?,?)",
            (
                new_id(),
                "analyze-project",
                None,
                None,
                analysis.run_id,
                "{}",
                "consumed",
                "{}",
                "now",
            ),
        )
    assert gui.runs(project)["runs"] == []
    pending_analysis = ExecutionContext(store.project_id, new_id(), str(repository))
    store.new_run(pending_analysis, purpose="analysis")
    assert gui.runs(project)["runs"] == []
    context = ExecutionContext(store.project_id, new_id(), str(store.root))
    store.new_run(context)
    rows = gui.runs(project)["runs"]
    assert [(row["run_id"], row["status"]) for row in rows] == [(context.run_id, "RUNNING")]


def test_actual_static_analysis_records_purpose_before_request_publication(tmp_path, monkeypatch):
    from corinthos.analysis import analyze_project
    from corinthos.engine.workflow import CoreEngine

    monkeypatch.setenv("CORINTHOS_HOME", str(tmp_path / "home"))
    repository = tmp_path / "repository"
    repository.mkdir()
    (repository / "sample.py").write_text("def sample():\n    return 1\n")
    record = ProjectCatalog().create("Managed", repository=repository)
    original_context = CoreEngine.context
    observed = []

    def inspect_pending_analysis(engine, *args, **kwargs):
        run = engine.store.run(kwargs["context"].run_id)
        observed.append(json.loads(run["context"])["purpose"])
        assert gui.runs(gui.project_ref(record["root"]))["runs"] == []
        return original_context(engine, *args, **kwargs)

    monkeypatch.setattr(CoreEngine, "context", inspect_pending_analysis)
    result = analyze_project(record)
    assert observed == ["analysis"]
    assert "ANALYSIS.md" in result["documents"]
    with EngineStore(record["root"]).connect() as db:
        run = db.execute("SELECT context FROM engine_runs").fetchone()
    assert json.loads(run["context"])["purpose"] == "analysis"
    assert gui.runs(gui.project_ref(record["root"]))["runs"] == []
