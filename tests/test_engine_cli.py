# SPDX-License-Identifier: MPL-2.0
import json

import pytest

from corinthos.application.service import invoke
from corinthos.engine.cli import standalone

pytestmark = pytest.mark.usefixtures("eligible_provider")


def test_standalone_cli_and_shared_queries_use_the_same_project(tmp_path, capsys):
    root = ["--root", str(tmp_path)]
    assert standalone(["engine", "init", *root]) == 0
    project = json.loads(capsys.readouterr().out)
    assert standalone(["idea", "add", *root, "--title", "Goal"]) == 0
    idea = json.loads(capsys.readouterr().out)
    assert (
        standalone(
            [
                "group",
                "add",
                *root,
                "--idea",
                idea["id"],
                "--title",
                "Independent",
                "--worktree",
                str(tmp_path),
            ]
        )
        == 0
    )
    group = json.loads(capsys.readouterr().out)
    assert (
        standalone(
            [
                "task",
                "add",
                *root,
                "--group",
                group["id"],
                "--title",
                "Task",
                "--description",
                "Original",
            ]
        )
        == 0
    )
    task = json.loads(capsys.readouterr().out)
    shared = invoke("engine.status", {"root": str(tmp_path)})
    assert shared["project_id"] == project["project_id"]
    assert shared["tasks"][0]["id"] == task["id"]
    assert standalone(["status", *root]) == 0
    assert json.loads(capsys.readouterr().out) == shared
    assert standalone(["get-groups", *root]) == 0
    assert json.loads(capsys.readouterr().out)["items"][0]["id"] == group["id"]
    assert standalone(["task", "remove", *root, "--id", "unknown"]) == 1
    assert "Unknown task" in capsys.readouterr().err


def test_cli_hides_archived_work_and_exposes_authorization_explicitly(
    tmp_path, capsys, monkeypatch
):
    from corinthos.engine import api
    from corinthos.engine.store import EngineStore

    store = EngineStore.initialize(tmp_path)
    idea = store.add("idea", title="Original")
    group = store.add("group", idea_id=idea["id"], title="Archived", worktree=str(tmp_path))
    store.update("group", group["id"], status="archived")
    root = ["--root", str(tmp_path)]
    assert standalone(["get-groups", *root]) == 0
    assert json.loads(capsys.readouterr().out)["items"] == []
    assert standalone(["get-groups", *root, "--include-archived"]) == 0
    assert json.loads(capsys.readouterr().out)["items"][0]["id"] == group["id"]
    received = []
    monkeypatch.setattr(
        api,
        "authorize_integrations",
        lambda path, ids: received.extend(ids) or {"status": "success"},
    )
    assert standalone(["authorize-integrations", *root, "--candidate", "tested-candidate"]) == 0
    assert received == ["tested-candidate"]


@pytest.mark.parametrize("status", ["blocked", "merged_unverified", "merge_outcome_unknown"])
def test_authorization_cli_returns_failure_for_unverified_completion(
    tmp_path, capsys, monkeypatch, status
):
    from corinthos.engine import api

    monkeypatch.setattr(api, "authorize_integrations", lambda root, ids: {"status": status})
    assert (
        standalone(
            ["authorize-integrations", "--root", str(tmp_path), "--candidate", "tested-candidate"]
        )
        == 2
    )
    assert json.loads(capsys.readouterr().out)["status"] == status


@pytest.mark.parametrize("status,expected", [("success", 0), ("merge_outcome_unknown", 2)])
def test_reconciliation_cli_is_explicit_and_retains_failure_status(
    tmp_path, capsys, monkeypatch, status, expected
):
    received = []

    def reconcile(root, ids):
        received.extend(ids)
        return {"status": status, "groups": []}

    monkeypatch.setattr("corinthos.engine.api.reconcile_integrations", reconcile)
    assert (
        standalone(
            ["reconcile-integrations", "--root", str(tmp_path), "--candidate", "saved-candidate"]
        )
        == expected
    )
    assert received == ["saved-candidate"]
    assert json.loads(capsys.readouterr().out)["status"] == status
