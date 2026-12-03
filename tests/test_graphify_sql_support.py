# SPDX-License-Identifier: MPL-2.0
import json
import sys
import tomllib
from pathlib import Path

import pytest

from corinthos.core_tooling import GraphService, ToolingError
from corinthos.core_tooling import graphify as graph_module


def test_distribution_includes_pinned_sql_parser_for_private_windows_runtime():
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert "tree-sitter-sql==0.3.13" in project["dependencies"]
    artifacts = json.loads((root / "platform/windows/artifacts.json").read_text(encoding="utf-8"))
    parser = next(item for item in artifacts["wheels"] if item["package"] == "tree-sitter-sql")
    assert parser["filename"] == "tree_sitter_sql-0.3.13-cp310-abi3-win_amd64.whl"
    assert parser["sha256"] == "3adea682a2567435965fbc37ce0daf1d05a0ef71f3d3fdd466470041c9245fad"


@pytest.mark.parametrize("mixed", [False, True])
def test_missing_sql_parser_identifies_language_without_publishing_partial_graph(
    tmp_path, monkeypatch, mixed
):
    source = tmp_path / "source"
    source.mkdir()
    (source / "schema.sql").write_text("CREATE TABLE patients (id INTEGER PRIMARY KEY);\n")
    if mixed:
        (source / "application.py").write_text("def application():\n    return 1\n")
    monkeypatch.setitem(sys.modules, "tree_sitter_sql", None)

    def forbidden(*args, **kwargs):
        pytest.fail("Missing parser must be reported before extraction starts")

    monkeypatch.setattr(graph_module, "start_process", forbidden)
    service = GraphService("project", source, tmp_path / "graphs")
    total = 2 if mixed else 1
    with pytest.raises(
        ToolingError, match=rf"SQL parser unavailable.*1 SQL file.*{total} code file"
    ):
        service.ensure()
    assert not service.current_file.exists()


def test_sql_only_source_builds_real_structure_and_reuses_fresh_generation(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    sql = source / "schema.sql"
    sql.write_text(
        "CREATE TABLE patients (id INTEGER PRIMARY KEY, name TEXT NOT NULL);\n"
        "CREATE TABLE visits (id INTEGER PRIMARY KEY, patient_id INTEGER REFERENCES patients(id));\n"
        "CREATE VIEW named_patients AS SELECT id, name FROM patients;\n"
    )
    service = GraphService("project", source, tmp_path / "graphs")
    snapshot = service.ensure()
    graph = json.loads(Path(snapshot["graph_path"]).read_text(encoding="utf-8"))
    labels = {node["label"] for node in graph["nodes"]}
    assert {"patients", "visits", "named_patients"} <= labels
    assert graph["links"]
    assert snapshot["no_code"] is False
    assert snapshot["code_coverage"] == {"code_files": 1, "sql_files": 1}
    assert service.ensure()["generation"] == snapshot["generation"]
    sql.write_text(sql.read_text() + "CREATE TABLE clinics (id INTEGER PRIMARY KEY);\n")
    changed = service.ensure()
    assert changed["fingerprint"] != snapshot["fingerprint"]
    changed_graph = json.loads(Path(changed["graph_path"]).read_text(encoding="utf-8"))
    assert "clinics" in {node["label"] for node in changed_graph["nodes"]}
    assert not (source / "graphify-out").exists()


def test_successful_process_with_missing_language_coverage_is_not_success(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    service = GraphService("project", source, tmp_path / "graphs")
    launch = graph_module.start_process

    def incomplete(arguments, **kwargs):
        return launch(
            [
                sys.executable,
                "-I",
                "-B",
                "-c",
                "import sys; print('warning: 1 .tf file(s) contributed nothing to the graph "
                "because a dependency is missing: tree_sitter_hcl not installed', file=sys.stderr)",
            ],
            **kwargs,
        )

    monkeypatch.setattr(graph_module, "start_process", incomplete)
    with pytest.raises(ToolingError, match="incomplete language coverage.*tree_sitter_hcl"):
        service._run(["extract", str(source)], tmp_path / "output")


def test_sql_only_import_completes_without_modifying_repository(tmp_path):
    from corinthos.analysis import analyze_project
    from corinthos.projects import CONTEXT_FILES, ProjectCatalog

    source = tmp_path / "source"
    source.mkdir()
    schema = source / "schema.sql"
    original = "CREATE TABLE patients (id INTEGER PRIMARY KEY);\n"
    schema.write_text(original)
    project = ProjectCatalog(tmp_path / "corinthos").import_project(
        source, description="Patient records", analyzer=analyze_project
    )
    assert project["status"] == "ready", project["import_error"]
    context = Path(project["root"]) / "context"
    assert sorted(path.name for path in context.iterdir()) == sorted(CONTEXT_FILES)
    assert "Graphify extracted" in (context / "ANALYSIS.md").read_text()
    assert "Patient records" in (context / "PROJECT.md").read_text()
    assert schema.read_text() == original
    assert list(source.iterdir()) == [schema]


def test_missing_sql_parser_keeps_last_verified_generation(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "app.py").write_text("def app():\n    return 1\n")
    service = GraphService("project", source, tmp_path / "graphs")
    previous = service.ensure()
    retained = service.current_file.read_bytes()
    (source / "schema.sql").write_text("CREATE TABLE patients (id INTEGER PRIMARY KEY);\n")
    monkeypatch.setitem(sys.modules, "tree_sitter_sql", None)
    with pytest.raises(ToolingError, match="SQL parser unavailable"):
        service.ensure()
    assert service.current_file.read_bytes() == retained
    assert Path(previous["graph_path"]).is_file()
