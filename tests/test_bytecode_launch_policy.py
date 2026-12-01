# SPDX-License-Identifier: MPL-2.0
"""Trusted child interpreters must leave installed Python payloads unchanged."""

import os
import subprocess
import sys

import pytest

from corinthos import gui, runtime, workspace
from corinthos.core_tooling import GraphService
from corinthos.core_tooling import graphify as graph_module


@pytest.mark.parametrize("owner", ["gui", "runtime", "graphify"])
def test_owned_python_launch_does_not_create_bytecode(
    tmp_path, monkeypatch, eligible_provider, owner
):
    command = None
    environment = {
        key: value for key, value in os.environ.items() if key.upper() != "PYTHONDONTWRITEBYTECODE"
    }

    def capture(arguments, **kwargs):
        nonlocal command, environment
        command = arguments
        environment = kwargs.get("env", environment)

        class Managed:
            returncode = 0
            process = type("Process", (), {"poll": lambda self: 0})()

            def finish(self):
                return True

        return Managed()

    with monkeypatch.context() as patch:
        if owner == "gui":
            patch.setattr(runtime, "_register", lambda *a: None)
            patch.setattr(gui.subprocess, "Popen", capture)
            gui._launch_operation("a" * 32)
        elif owner == "runtime":
            project = tmp_path / "project"
            workspace.initialize(project)
            patch.setattr(runtime, "_register", lambda *a: None)
            patch.setattr(runtime.subprocess, "Popen", capture)
            runtime.start(project, "implement-feature", command=[sys.executable, "-c", "pass"])
        else:
            source = tmp_path / "source"
            source.mkdir()
            service = GraphService("fixture", source, tmp_path / "graphs")
            patch.setattr(graph_module, "start_process", capture)
            service._run(["query", "fixture"], tmp_path / "output")

    assert command is not None
    payload = tmp_path / "installed-payload"
    payload.mkdir()
    (payload / "payload_probe.py").write_text("VALUE = 'imported'\n")
    probe = (
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "import payload_probe; assert payload_probe.VALUE == 'imported'"
    )
    subprocess.run(
        [*command[: command.index("-m")], "-c", probe, str(payload)],
        env=environment,
        check=True,
        capture_output=True,
        timeout=15,
    )
    assert not list(payload.rglob("*.pyc"))
    assert not (payload / "__pycache__").exists()
