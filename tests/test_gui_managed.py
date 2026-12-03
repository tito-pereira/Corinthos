# SPDX-License-Identifier: MPL-2.0
import sys
import tempfile
import time
from pathlib import Path

import pytest

from corinthos import gui
from corinthos.engine.store import EngineStore
from corinthos.projects import ProjectCatalog


@pytest.fixture
def catalog(tmp_path, monkeypatch, eligible_provider):
    monkeypatch.setenv("CORINTHOS_HOME", str(tmp_path / "home"))
    eligible_provider()
    monkeypatch.setattr(gui, "_launch_operation", lambda _: None)
    return ProjectCatalog()


def perform(operation):
    gui.perform(operation["operation_id"])
    return gui.operation_get(operation["operation_id"])


def test_create_is_python_only_and_managed(catalog, tmp_path):
    repo = tmp_path / "source"
    repo.mkdir()
    result = perform(gui.create("Example", "User purpose", repository=str(repo)))
    assert result["status"] == "SUCCEEDED", result
    project = result["project"]
    assert project["repository"] == str(repo)
    assert project["managed"] is True
    root = Path(project["root"])
    assert len(list((root / "context").iterdir())) == 5
    assert not (root / "repo").exists()
    assert not (root / "context_agents").exists()
    assert gui.open_selected(str(root / "context"))["project_id"] == project["project_id"]


@pytest.fixture
def unmanaged_source():
    # A checkout-contained pytest directory can inherit the developer's real workspace.
    with tempfile.TemporaryDirectory(prefix="corinthos-unmanaged-source-") as temporary:
        repo = Path(temporary) / "source"
        repo.mkdir()
        yield repo


def test_failed_import_retains_project_and_retry_uses_same_identity(
    catalog, unmanaged_source, monkeypatch
):
    repo = unmanaged_source

    def fail(*args, **kwargs):
        raise RuntimeError("Graph analysis unavailable")

    monkeypatch.setattr("corinthos.analysis.analyze_project", fail)
    failed = perform(gui.import_selected(str(repo), "Owner description")["operation"])
    assert failed["status"] == "FAILED", failed
    project = failed["project"]
    assert project["status"] == "failed"
    assert "Owner description" in (Path(project["root"]) / "context/PROJECT.md").read_text()
    monkeypatch.setattr(
        "corinthos.analysis.analyze_project", lambda *a, **k: {"ANALYSIS.md": "Technical analysis"}
    )
    retried = perform(
        gui.import_selected(project["root"], action="retry", project=project)["operation"]
    )
    assert retried["status"] == "SUCCEEDED", retried
    assert retried["project"]["project_id"] == project["project_id"]
    assert retried["project"]["status"] == "ready"


def test_lists_are_sqlite_backed_and_selected_groups_only_are_dispatched(
    catalog, tmp_path, monkeypatch
):
    repo = tmp_path / "source"
    repo.mkdir()
    project = gui.project_ref(catalog.create("Example", repository=repo)["root"])
    assert gui.summary(project, "ideas")["empty"]
    assert gui.summary(project, "tasks")["empty"]
    store = EngineStore(project["root"])
    store.add("decision", title="Keep SQLite", description="Confirmed decision")
    idea = store.add("idea", title="Build")
    one = store.add("group", title="First", idea_id=idea["id"], worktree=str(repo))
    other = tmp_path / "other"
    other.mkdir()
    two = store.add("group", title="Second", idea_id=idea["id"], worktree=str(other))
    ideas = gui.summary(project, "ideas")["items"]
    assert "Build" in ideas
    assert "Keep SQLite: Confirmed decision" in ideas
    assert len(gui.summary(project, "tasks")["groups"]) == 2
    seen = []

    def execute(root, group_ids, provider, **kwargs):
        seen.extend(group_ids)
        return {"status": "success", "groups": [{"group_id": group_ids[0]}]}

    monkeypatch.setattr("corinthos.providers.command_for", lambda _: ["unused"])
    monkeypatch.setattr("corinthos.engine.api.execute", execute)
    final = perform(gui.execute_tasks(project, "fixture", [two["id"]])["operation"])
    assert final["status"] == "SUCCEEDED", final
    assert seen == [two["id"]]
    assert one["id"] not in seen
    with pytest.raises(ValueError):
        gui.execute_tasks(project, "fixture", ["unknown"])


def test_managed_conversation_isolates_then_applies_external_source(
    tmp_path, monkeypatch, eligible_provider
):
    from corinthos import providers, runtime

    monkeypatch.setenv("CORINTHOS_HOME", str(tmp_path / "home"))
    eligible_provider()
    source = tmp_path / "source"
    source.mkdir()
    (source / "original.py").write_text("def original():\n    return 1\n")
    project = gui.project_ref(ProjectCatalog().create("Example", repository=source)["root"])
    script = tmp_path / "provider.py"
    script.write_text(
        "from pathlib import Path\nimport sys\nsys.stdin.read()\nPath('repo/chat-result.txt').write_text('isolated change')\nprint('Conversation result')\n"
    )
    providers.configure_provider("fixture", [sys.executable, str(script)])

    def wait(operation):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            value = gui.operation_get(operation["operation_id"])
            if value["status"] not in runtime.ACTIVE:
                return value
            time.sleep(0.03)
        raise AssertionError(value)

    conversation = gui.conversation_open(project)
    result = wait(
        gui.conversation_send(conversation["conversation_id"], "Make the change", "fixture")
    )
    assert result["status"] == "SUCCEEDED", result
    assert not (source / "chat-result.txt").exists()
    applied = wait(gui.run_action(project, result["run"]["run_id"], "apply"))
    assert applied["status"] == "SUCCEEDED", applied
    assert (source / "chat-result.txt").read_text() == "isolated change"
    root = Path(project["root"])
    assert runtime._directory(root) == root / "agents/runtime"
    assert not (root / "context_agents").exists()
    assert not (root / "repo").exists()
    assert not (root / ".agents").exists()


def test_every_group_is_reachable_through_summary_pages(catalog, tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    project = gui.project_ref(catalog.create("Example", repository=source)["root"])
    store = EngineStore(project["root"])
    idea = store.add("idea", title="Plan")
    expected = {
        store.add(
            "group", title=f"Group {index} " + "x" * 100, idea_id=idea["id"], worktree=str(source)
        )["id"]
        for index in range(115)
    }
    cursor, received = 0, set()
    while cursor is not None:
        result = gui.summary(project, "tasks", cursor)
        received.update(row["id"] for row in result["groups"])
        if result["next_cursor"] is not None:
            assert result["next_cursor"] > cursor
        cursor = result["next_cursor"]
    assert received == expected


def test_managed_cleanup_retains_fixed_context_and_sql_records(catalog):
    from corinthos import continuity

    project = catalog.create("Example")
    root = Path(project["root"])
    store = EngineStore(root)
    store.add("decision", title="Retain history")
    before = {path.name: path.read_bytes() for path in (root / "context").iterdir()}
    result = continuity.cleanup(
        root, "planning", summary="Saved the outcome", resolved_decisions=True
    )
    assert result["removed"] == []
    assert {path.name: path.read_bytes() for path in (root / "context").iterdir()} == before
    assert store.list("decision")[0]["title"] == "Retain history"
