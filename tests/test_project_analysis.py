# SPDX-License-Identifier: MPL-2.0
from pathlib import Path

import pytest

from corinthos.analysis import analyze_project
from corinthos.projects import ProjectCatalog


def test_restore_owned_analysis_works_without_admitting_normal_work(tmp_path):
    import sqlite3

    from corinthos.engine.store import EngineStore
    from corinthos.filesystem import file_lock

    repository = tmp_path / "source"
    repository.mkdir()
    (repository / "sample.py").write_text("def sample():\n    return 1\n")
    home = tmp_path / "corinthos"
    project = ProjectCatalog(home).create("Restore analysis", repository=repository)
    root = Path(project["root"])
    store = EngineStore(root)
    with store.connect() as db:
        db.execute("INSERT OR REPLACE INTO engine_meta(key,value) VALUES('lifecycle','restoring')")
    with sqlite3.connect(home / "state/corinthos.sqlite3") as db:
        db.execute(
            "INSERT OR REPLACE INTO project_lifecycle(project_id,state) VALUES(?,'restoring')",
            (store.project_id,),
        )
    with pytest.raises(ValueError, match="not active"):
        analyze_project(project)
    with file_lock(root / "agents/state/run.lock"):
        result = analyze_project({**project, "_restoring_analysis": True})
    assert "Static technical findings" in result["documents"]["ANALYSIS.md"]
    assert result["metadata"]["repository"] == str(repository)
    with pytest.raises(ValueError, match="not active"):
        analyze_project(project)


def test_static_analysis_reuses_graph_and_tracks_external_source(tmp_path):
    repo = tmp_path / "source"
    repo.mkdir()
    source = repo / "example.py"
    source.write_text("def example():\n    return 1\n")
    catalog = ProjectCatalog(tmp_path / "corinthos")
    project = catalog.create("Example", "Owner purpose", repository=repo)
    result = analyze_project(project)
    assert "ANALYSIS.md" in result["documents"]
    assert "No tests were executed" in result["documents"]["ANALYSIS.md"]
    assert result["metadata"]["repository"] == str(repo)
    repeated = analyze_project(project)
    assert repeated["metadata"]["reused"] is True
    source.write_text("def example():\n    return 2\n")
    changed = analyze_project(project)
    assert changed["metadata"]["source_fingerprint"] != result["metadata"]["source_fingerprint"]
    assert "Owner purpose" in (Path(project["root"]) / "context/PROJECT.md").read_text()
    assert not (repo / "graphify-out").exists()


def test_readme_only_import_is_ready_without_claiming_code_extraction(tmp_path):
    repo = tmp_path / "source"
    repo.mkdir()
    (repo / "README.md").write_text("# A new project\n")
    project = ProjectCatalog(tmp_path / "corinthos").import_project(
        repo, description="Build a new application", analyzer=analyze_project
    )
    assert project["status"] == "ready", project["import_error"]
    analysis = (Path(project["root"]) / "context/ANALYSIS.md").read_text()
    assert "No code graph was extracted" in analysis
    assert "No model inference was run" in analysis
    assert sorted(path.name for path in repo.iterdir()) == ["README.md"]


def test_real_import_analysis_publishes_fixed_docs_without_reentrant_lock(tmp_path):
    repo = tmp_path / "source"
    repo.mkdir()
    (repo / "sample.py").write_text("def sample():\n    return 1\n")
    project = ProjectCatalog(tmp_path / "corinthos").import_project(
        repo, description="Owner's project purpose", analyzer=analyze_project
    )
    assert project["status"] == "ready", project["import_error"]
    root = Path(project["root"])
    assert "Graphify" in (root / "context/ARCHITECTURE.md").read_text()
    assert "No tests were executed" in (root / "context/CURRENT_STATE.md").read_text()
    assert len(list((root / "context").iterdir())) == 5
    assert analyze_project(project)["metadata"]["reused"] is True
    architecture = root / "context/ARCHITECTURE.md"
    architecture.write_text(
        architecture.read_text() + "\nOwner correction: keep the event queue.\n"
    )
    corrected = analyze_project(project)
    assert corrected["metadata"]["reused"] is False
    from corinthos.engine.store import EngineStore

    EngineStore(root).add("decision", title="Keep the queue", description="Explicit owner decision")
    decisions_changed = analyze_project(project)
    assert (
        decisions_changed["metadata"]["input_fingerprint"]
        != corrected["metadata"]["input_fingerprint"]
    )
