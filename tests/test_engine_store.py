# SPDX-License-Identifier: MPL-2.0
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier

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


def test_initialization_preserves_an_incompatible_database(tmp_path):
    base = tmp_path / "context_agents/corinthos/engine"
    base.mkdir(parents=True)
    database = base / "application.sqlite3"
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE engine_meta(key TEXT PRIMARY KEY,value TEXT)")
        db.executemany(
            "INSERT INTO engine_meta VALUES(?,?)",
            [
                ("schema", "different"),
                ("root", str(tmp_path)),
                ("project_id", "existing"),
            ],
        )
    before = database.read_bytes()
    with pytest.raises(ValueError, match="schema"):
        EngineStore.initialize(tmp_path)
    assert database.read_bytes() == before


def test_concurrent_attempt_creation_returns_each_callers_own_record(tmp_path, monkeypatch):
    store = EngineStore.initialize(tmp_path)
    idea = store.add("idea", title="Goal")
    group = store.add("group", idea_id=idea["id"], title="Group", worktree=str(tmp_path))
    task = store.add("task", group_id=group["id"], title="Task")
    barrier = Barrier(8)
    original_connect = store.connect

    @contextmanager
    def synchronize_committed_writes():
        with original_connect() as db:
            yield db
            changed = db.total_changes > 0
        if changed:
            barrier.wait(timeout=10)

    monkeypatch.setattr(store, "connect", synchronize_committed_writes)

    def create(index):
        return index, store.attempt(task["id"], f"Caller {index}")

    with ThreadPoolExecutor(max_workers=8) as workers:
        results = list(workers.map(create, range(32)))
    assert len({row["id"] for _, row in results}) == 32
    assert all(row["instructions"] == f"Caller {index}" for index, row in results)
