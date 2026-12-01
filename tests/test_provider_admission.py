# SPDX-License-Identifier: MPL-2.0
import json
import sys

import pytest

from corinthos import cli, project_cli, runtime
from corinthos.application.service import OPERATIONS, invoke
from corinthos.engine import cli as engine_cli
from corinthos.errors import IntegrityError
from corinthos.workspace import initialize


def test_unverified_rpc_cannot_create_project_but_recovery_methods_remain(tmp_path, monkeypatch):
    root = tmp_path / "not-created"
    with pytest.raises(IntegrityError, match="verification"):
        invoke("project.init", {"root": str(root)})
    assert not root.exists()
    result = invoke("gui.create", {"name": "Project", "description": "Text"})
    assert result["ok"] is False and "verification" in result["error"].lower()
    monkeypatch.setitem(
        OPERATIONS, "run.cancel", lambda root, run_id: {"run_id": run_id, "cancelled": True}
    )
    assert invoke("run.cancel", {"root": str(root), "run_id": "owned"})["cancelled"]
    assert invoke("gui.providers.get", {})["value"]["project_access"] is False
    assert "version" in invoke("system.version", {})


def test_cli_and_raw_engine_command_cannot_bypass_paid_access(tmp_path, capsys):
    assert (
        project_cli.main(
            [
                "create",
                "--name",
                "Blocked",
                "--description",
                "Text",
                "--home",
                str(tmp_path / "home"),
            ]
        )
        == 1
    )
    assert "verification" in capsys.readouterr().err.lower()
    assert cli.main(["project", "init", "--root", str(tmp_path / "blocked")]) == 1
    assert "verification" in capsys.readouterr().err.lower()
    root = tmp_path / "project"
    initialize(root)
    command = json.dumps([sys.executable, "-c", "raise SystemExit(99)"])
    assert (
        engine_cli.main(
            ["run", "--root", str(root), "--group", "selected", "--command-json", command]
        )
        == 1
    )
    assert "verification" in capsys.readouterr().err.lower()


def test_direct_runtime_custom_command_needs_paid_admission(tmp_path):
    root = tmp_path / "project"
    initialize(root)
    with pytest.raises(IntegrityError, match="verification"):
        runtime.start(root, "implement-feature", command=[sys.executable, "-c", "pass"])


@pytest.mark.parametrize("state", ["free", "stale"])
def test_unpaid_or_expired_proof_cannot_create_project(
    tmp_path, monkeypatch, eligible_provider, state
):
    settings = eligible_provider()
    value = settings.read()
    observation = value["providers"]["codex"]["observation"]
    if state == "free":
        settings.observe(
            "codex", value["generation"], {**observation, "eligible": False, "plan": "free"}
        )
    else:
        monkeypatch.setattr(
            "corinthos.provider_settings.time.time", lambda: observation["checked_at"] + 300
        )
    with pytest.raises(IntegrityError, match="verification"):
        invoke("project.init", {"root": str(tmp_path / "blocked")})
