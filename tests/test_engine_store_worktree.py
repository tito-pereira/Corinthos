# SPDX-License-Identifier: MPL-2.0
import os

import pytest

from corinthos.engine.store import EngineStore
from corinthos.errors import ConflictError, IntegrityError
from corinthos.filesystem import file_lock


def _group(tmp_path):
    store = EngineStore.initialize(tmp_path)
    idea = store.add("idea", title="Goal")
    group = store.add("group", title="Group", idea_id=idea["id"], worktree=str(tmp_path))
    return store, group


def test_edited_worktree_is_normalized_like_creation(tmp_path, monkeypatch):
    store, group = _group(tmp_path)
    worktree = tmp_path / "other"
    worktree.mkdir()
    monkeypatch.chdir(tmp_path)
    updated = store.update("group", group["id"], worktree="other")
    assert updated["worktree"] == str(worktree.absolute())
    created = store.add("group", title="Other", idea_id=group["idea_id"], worktree="other")
    assert updated["worktree"] == created["worktree"]


@pytest.mark.parametrize("path", ["missing", "file.py", ""])
def test_invalid_edited_worktree_preserves_the_group(tmp_path, path):
    store, group = _group(tmp_path)
    (tmp_path / "file.py").write_text("pass\n", encoding="utf-8")
    selected = str(tmp_path / path) if path else path
    with pytest.raises(ValueError, match="working directory"):
        store.update("group", group["id"], worktree=selected)
    assert store.get("group", group["id"])["worktree"] == group["worktree"]


@pytest.mark.skipif(
    os.name == "nt", reason="Windows symlink creation requires a separate privilege."
)
def test_edited_worktree_rejects_a_symlink(tmp_path):
    store, group = _group(tmp_path)
    link = tmp_path / "linked"
    link.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(IntegrityError):
        store.update("group", group["id"], worktree=str(link))
    assert store.get("group", group["id"])["worktree"] == group["worktree"]


def test_live_owner_excludes_planning_edits_but_allows_status_updates(tmp_path):
    store, group = _group(tmp_path)
    task = store.add("task", title="First", group_id=group["id"])
    with file_lock(store.base / "run.lock", blocking=False):
        for operation in (
            lambda: store.update("group", group["id"], worktree=str(tmp_path)),
            lambda: store.update("group", group["id"], idea_id=group["idea_id"]),
            lambda: store.update("task", task["id"], group_id=group["id"]),
            lambda: store.add("task", title="Second", group_id=group["id"]),
            lambda: store.remove("task", task["id"]),
            lambda: store.remove("group", group["id"]),
        ):
            with pytest.raises(ConflictError):
                operation()
        assert store.update("task", task["id"], status="running")["status"] == "running"
        assert store.update("group", group["id"], status="running")["status"] == "running"
    assert len(store.list("task", group_id=group["id"])) == 1
    assert store.update("task", task["id"], title="Renamed")["title"] == "Renamed"
