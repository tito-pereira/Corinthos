# SPDX-License-Identifier: MPL-2.0
from pathlib import Path

import pytest

from corinthos import gui, provider_service
from corinthos.application.service import invoke
from corinthos.engine.store import EngineStore
from corinthos.projects import ProjectCatalog
from corinthos.workspace import initialize


@pytest.fixture
def project(tmp_path, monkeypatch, eligible_provider):
    monkeypatch.setenv("CORINTHOS_HOME", str(tmp_path / "home"))
    eligible_provider()
    created = ProjectCatalog().create("Ideas", "Owner purpose")
    return gui.project_ref(created["root"])


def test_add_idea_is_project_bound_and_immediately_visible_with_decisions(project):
    store = EngineStore(project["root"])
    store.add("decision", title="Keep history", description="An existing decision")
    result = invoke(
        "gui.idea.add",
        {"project": project, "title": "  New capability  ", "description": "User's next idea"},
    )
    assert result["ok"], result
    idea = result["value"]
    assert store.get("idea", idea["id"]) == {
        "id": idea["id"],
        "title": "New capability",
        "description": "User's next idea",
    }
    assert gui.summary(project, "ideas")["items"] == [
        "New capability: User's next idea",
        "Keep history: An existing decision",
    ]
    assert store.list("group") == []
    assert store.list("task") == []


def test_new_ideas_do_not_hide_authored_decision_fallback(project):
    path = Path(project["root"]) / "context/DECISIONS.md"
    path.write_text("# Decisions\n\n- [ ] Retain authored direction.\n", encoding="utf-8")
    EngineStore(project["root"]).add("idea", title="A new idea", description="")
    result = gui.summary(project, "ideas")
    assert result["items"] == ["A new idea", "Retain authored direction."]


@pytest.mark.parametrize("title", [" ", "x" * 161])
def test_idea_validation_and_identity_errors_do_not_create_rows(project, title):
    result = invoke("gui.idea.add", {"project": project, "title": title, "description": ""})
    assert result["ok"] is False
    assert EngineStore(project["root"]).list("idea") == []
    forged = {**project, "project_id": "another-project"}
    result = invoke("gui.idea.add", {"project": forged, "title": "Wrong owner"})
    assert result["ok"] is False
    assert EngineStore(project["root"]).list("idea") == []


def test_idea_creation_uses_paid_access_without_provider_execution(project, monkeypatch):
    def denied():
        raise ValueError("Paid account required")

    monkeypatch.setattr(provider_service, "require_access", denied)
    result = invoke("gui.idea.add", {"project": project, "title": "Must not be saved"})
    assert result == {"ok": False, "error": "Paid account required"}
    assert EngineStore(project["root"]).list("idea") == []


def test_legacy_idea_creation_reports_import_requirement_without_migration(project, tmp_path):
    root = tmp_path / "legacy"
    initialize(root)
    result = invoke("gui.idea.add", {"project": gui.project_ref(root), "title": "Legacy idea"})
    assert result["ok"] is False
    assert "import this project first" in result["error"]
    assert not (root / "agents/state/application.sqlite3").exists()
