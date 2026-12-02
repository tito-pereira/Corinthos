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
