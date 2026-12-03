# SPDX-License-Identifier: MPL-2.0
import json
from copy import deepcopy
from importlib.resources import files
from pathlib import Path
from types import SimpleNamespace

import pytest

from corinthos import provider_service
from corinthos.analysis import analyze_project
from corinthos.core_tooling import ToolingError
from corinthos.engine.workflow import CoreEngine
from corinthos.native_provider import NativeProvider
from corinthos.projects import ProjectCatalog
from corinthos.provider_settings import ProviderSettings


def sql_project(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "schema.sql").write_text(
        "CREATE TABLE appointments (id INTEGER PRIMARY KEY);\n"
        "CREATE TABLE prescriptions (id INTEGER PRIMARY KEY, "
        "appointment_id INTEGER REFERENCES appointments(id));\n"
    )
    project = ProjectCatalog(tmp_path / "corinthos").create(
        "Clinic", "Owner's clinic scheduling project", repository=source
    )
    return project, source


def admitted_context(eligible_provider):
    settings = ProviderSettings()
    for tier in ("High", "Medium", "Low"):
        settings.set_tier("codex", tier, "fixture-model")
    return NativeProvider("codex").capture_data


def test_native_analysis_receives_usable_sql_context_after_zero_hit_query(
    tmp_path, monkeypatch, eligible_provider
):
    project, source = sql_project(tmp_path)
    original = (source / "schema.sql").read_bytes()
    seen = []

    def complete(command, prompt, cwd, model, **options):
        request = json.loads(prompt.split("\n\nRequest:\n", 1)[1])
        seen.append(request)
        receipt = request["action_receipts"]["graph.query"]
        assert receipt["status"] == "no-matches" and receipt["exit_code"] == 4
        assert "no-matches" in request["instructions"]
        assert "not a failed required action" in request["instructions"]
        assert "schema.sql" in request["graph"]["text"]
        assert "appointments" in request["graph"]["text"]
        assert "prescriptions" in request["graph"]["text"]
        assert Path(receipt["stdout_path"]).read_text().strip() == "No matching nodes found."
        assert options["read_only"] is True
        return {
            "structured_output": {
                "status": "success",
                "report": "## Observed SQL structure\n\n" + request["graph"]["text"],
                "instructions": None,
                "findings_json": None,
            },
            "model": model,
        }

    monkeypatch.setattr(provider_service, "_adapter", lambda _: SimpleNamespace(complete=complete))
    context = admitted_context(eligible_provider)
    result = analyze_project(project, "codex", native_context=context)
    assert "schema.sql" in result["documents"]["ANALYSIS.md"]
    assert (
        "Owner's clinic scheduling project"
        in (Path(project["root"]) / "context/PROJECT.md").read_text()
    )
    repeated = analyze_project(project, "codex", native_context=context)
    assert repeated["metadata"]["reused"] is True
    assert repeated["metadata"]["graph_generation"] == result["metadata"]["graph_generation"]
    assert len(seen) == 1
    assert (source / "schema.sql").read_bytes() == original


def test_valid_no_hit_context_does_not_override_a_real_analysis_blocker(
    tmp_path, monkeypatch, eligible_provider
):
    project, _ = sql_project(tmp_path)
    before = {
        path.name: path.read_bytes() for path in (Path(project["root"]) / "context").iterdir()
    }

    def complete(*args, **kwargs):
        return {
            "structured_output": {
                "status": "blocked",
                "report": "The owner must resolve conflicting project requirements.",
                "instructions": None,
                "findings_json": None,
            }
        }

    monkeypatch.setattr(provider_service, "_adapter", lambda _: SimpleNamespace(complete=complete))
    with pytest.raises(ValueError, match="conflicting project requirements"):
        analyze_project(project, "codex", native_context=admitted_context(eligible_provider))
    assert {
        path.name: path.read_bytes() for path in (Path(project["root"]) / "context").iterdir()
    } == before


def test_every_model_graph_query_skill_documents_the_normal_empty_search_outcome():
    resources = files("corinthos.resources")
    stages = json.loads(resources.joinpath("workflows/cor3.json").read_text())["stages"]
    for stage, profile in stages.items():
        if "graph.query" not in profile["required_actions"] or profile.get("deterministic"):
            continue
        instructions = resources.joinpath("blueprint/.agents/skills", stage, "SKILL.md").read_text()
        assert "no-matches" in instructions, stage
        assert "completed search" in instructions, stage


def test_empty_search_evidence_still_requires_matching_binding_exit_and_source(tmp_path):
    project, source = sql_project(tmp_path)
    with CoreEngine(project["root"]) as engine:
        request = engine.context("analyze-project")
        assert request["action_receipts"]["graph.query"]["status"] == "no-matches"
        engine._validate_request(request)
        foreign = deepcopy(request)
        foreign["action_receipts"]["graph.query"]["binding"]["request_id"] = "foreign"
        with pytest.raises(ToolingError, match="another request"):
            engine._validate_request(foreign)
        unexpected = deepcopy(request)
        unexpected["action_receipts"]["graph.query"]["exit_code"] = 3
        with pytest.raises(ToolingError, match="stale or was not executed"):
            engine._validate_request(unexpected)
        (source / "schema.sql").write_text(
            "CREATE TABLE replaced_source (id INTEGER PRIMARY KEY);\n"
        )
        with pytest.raises(ToolingError, match="stale"):
            engine._validate_request(request)
