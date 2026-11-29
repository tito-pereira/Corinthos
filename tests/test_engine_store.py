# SPDX-License-Identifier: MPL-2.0
import pytest

from corinthos.engine.store import EngineStore


def test_attempt_history_is_authoritative_and_exports_are_recreatable(tmp_path):
    store = EngineStore.initialize(tmp_path)
    idea = store.add("idea", title="Example")
    group = store.add("group", idea_id=idea["id"], title="Independent", worktree=str(tmp_path))
    task = store.add("task", group_id=group["id"], title="Do it", description="Original goal")
    first = store.attempt(task["id"])
    store.report(first["id"], "implementation", "First change", "implemented")
    store.report(first["id"], "review", "Needs a fix", "changes-needed")
    second = store.attempt(task["id"], "Keep the original goal and fix the bug")
    assert [row["number"] for row in store.attempts(task["id"])] == [1, 2]
    assert store.get("task", task["id"])["description"] == "Original goal"
    paths = store.export_task(task["id"])
    assert "Attempt 1" in paths["task-description.md"].read_text(encoding="utf-8")
    assert "Attempt 2" in paths["task-description.md"].read_text(encoding="utf-8")
    paths["implement-report.md"].write_text("discardable view", encoding="utf-8")
    assert "First change" in store.export_task(task["id"])["implement-report.md"].read_text()
    assert second["task_id"] == task["id"]
    assert EngineStore(tmp_path).project_id == store.project_id


def test_missing_project_and_invalid_relationships_are_explicit(tmp_path):
    with pytest.raises(ValueError):
        EngineStore(tmp_path)
    store = EngineStore.initialize(tmp_path)
    with pytest.raises(ValueError):
        store.add("task", group_id="missing", title="Orphan")
