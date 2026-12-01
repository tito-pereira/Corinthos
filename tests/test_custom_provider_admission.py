# SPDX-License-Identifier: MPL-2.0
import json
import sys
import time
from types import SimpleNamespace

import pytest

from corinthos import gui, provider_service, providers
from corinthos.engine import cli as engine_cli
from corinthos.engine.provider import CommandProvider, provider_for
from corinthos.engine.store import EngineStore
from corinthos.errors import IntegrityError
from corinthos.filesystem import file_lock


def command(tmp_path):
    script = tmp_path / "provider.py"
    script.write_text(
        "import json,sys\nfrom pathlib import Path\nr=json.load(sys.stdin)\n"
        "with Path('dispatches.txt').open('a') as f: f.write(r['stage']+'\\n')\n"
        "print(json.dumps({'status':'success','report':r['stage']}))\n"
    )
    return [sys.executable, str(script)]


def test_real_custom_command_requires_paid_admission(tmp_path):
    with pytest.raises(IntegrityError, match="verification"):
        CommandProvider(command(tmp_path))
    assert not (tmp_path / "dispatches.txt").exists()


@pytest.mark.parametrize("change", ["disconnect", "ineligible", "expired", "replacement"])
def test_custom_command_rechecks_each_phase_without_retargeting(
    tmp_path, monkeypatch, eligible_provider, change
):
    settings = eligible_provider()
    provider = CommandProvider(command(tmp_path))
    assert provider.run({"stage": "first"}, tmp_path)["status"] == "success"
    state = settings.read()
    observed = state["providers"]["codex"]["observation"]
    if change == "disconnect":
        settings.disconnect()
    elif change == "ineligible":
        settings.observe("codex", state["generation"], {**observed, "eligible": False})
    elif change == "replacement":
        eligible_provider()
    else:
        monkeypatch.setattr(
            "corinthos.provider_settings.time.time", lambda: observed["checked_at"] + 301
        )
        monkeypatch.setattr(
            provider_service,
            "_adapter",
            lambda _: SimpleNamespace(probe=lambda *a, **k: {**observed, "eligible": False}),
        )
    with pytest.raises(IntegrityError, match="verification|connection"):
        provider.run({"stage": "second"}, tmp_path)
    assert (tmp_path / "dispatches.txt").read_text().splitlines() == ["first"]


def test_custom_command_refreshes_expired_proof_in_its_owned_worker(
    tmp_path, monkeypatch, eligible_provider
):
    from corinthos.provider_adapters.transport import _OWNER

    settings = eligible_provider()
    provider = CommandProvider(command(tmp_path))
    state = settings.read()
    observed = state["providers"]["codex"]["observation"]
    monkeypatch.setattr(
        "corinthos.provider_settings.time.time", lambda: observed["checked_at"] + 301
    )
    ownership = []

    def probe(*args, **kwargs):
        ownership.append(_OWNER.get())
        assert kwargs["login"] is False
        assert not kwargs["cancelled"]()
        return observed

    monkeypatch.setattr(provider_service, "_adapter", lambda _: SimpleNamespace(probe=probe))
    with file_lock(tmp_path / "owner.lock") as owner:
        assert provider.run({"stage": "first"}, tmp_path, owner_fd=owner.fileno())["status"] == (
            "success"
        )
        assert ownership == [owner.fileno()]
    assert settings.read()["generation"] == state["generation"]
    assert (tmp_path / "dispatches.txt").read_text().splitlines() == ["first"]


def test_queued_custom_conversation_cannot_use_a_replacement_paid_connection(
    tmp_path, monkeypatch, eligible_provider
):
    script = tmp_path / "conversation.py"
    marker = tmp_path / "conversation-launched.txt"
    script.write_text(
        "import sys\nfrom pathlib import Path\nsys.stdin.read()\n"
        f"Path({str(marker)!r}).write_text('launched')\nprint('answer')\n"
    )
    providers.configure_provider("custom", [sys.executable, str(script)])
    monkeypatch.setattr(gui, "_launch_operation", lambda _: None)
    conversation = gui.conversation_open()
    queued = gui.conversation_send(conversation["conversation_id"], "hello", "custom")
    eligible_provider()
    gui.perform(queued["operation_id"])
    final = gui._read_op(queued["operation_id"])
    assert final["status"] == "FAILED", final
    assert "connection changed" in final["error"]
    assert not marker.exists()


def test_raw_cli_keeps_the_binding_captured_before_execution(
    tmp_path, monkeypatch, eligible_provider, capsys
):
    root = tmp_path / "project"
    root.mkdir()
    EngineStore.initialize(root)
    execute = engine_cli.execute

    def replace_before_execution(args):
        eligible_provider()
        return execute(args)

    def run_groups(self, group_ids, command, *args, **kwargs):
        return provider_for(command).run({"stage": "first"}, tmp_path)

    monkeypatch.setattr(engine_cli, "execute", replace_before_execution)
    monkeypatch.setattr("corinthos.engine.workflow.CoreEngine.run_groups", run_groups)
    assert (
        engine_cli.main(
            [
                "run",
                "--root",
                str(root),
                "--group",
                "selected",
                "--command-json",
                json.dumps(command(tmp_path)),
            ]
        )
        == 1
    )
    assert "connection changed" in capsys.readouterr().err
    assert not (tmp_path / "dispatches.txt").exists()


def test_native_cli_keeps_the_provider_captured_before_execution(
    tmp_path, monkeypatch, eligible_provider, capsys
):
    root = tmp_path / "project"
    root.mkdir()
    EngineStore.initialize(root)
    settings = eligible_provider()
    settings.set_tier("codex", "High", "fixture-model")
    execute = engine_cli.execute
    calls = []

    def replace_before_execution(args):
        eligible_provider()
        return execute(args)

    def run_groups(self, group_ids, command, *args, **kwargs):
        return provider_for(command, name="codex").run(
            {
                "stage": "implement-feature",
                "model_potency": "High",
                "requested_model": "fixture-model",
                "requested_reasoning_effort": None,
            },
            tmp_path,
        )

    monkeypatch.setattr(engine_cli, "execute", replace_before_execution)
    monkeypatch.setattr("corinthos.engine.workflow.CoreEngine.run_groups", run_groups)
    monkeypatch.setattr(
        provider_service,
        "_adapter",
        lambda _: SimpleNamespace(
            complete=lambda *a, **k: (
                calls.append(a)
                or {
                    "structured_output": {"status": "success", "report": "first"},
                    "usage": None,
                    "model": None,
                }
            )
        ),
    )
    assert (
        engine_cli.main(["run", "--root", str(root), "--group", "selected", "--provider", "codex"])
        == 1
    )
    assert "connection changed" in capsys.readouterr().err
    assert calls == []


def test_queued_custom_refresh_retains_the_gui_worker_owner(
    tmp_path, monkeypatch, eligible_provider
):
    from corinthos.provider_adapters.transport import _OWNER, native_owner

    script = tmp_path / "conversation.py"
    script.write_text("import sys\nsys.stdin.read()\nprint('answer')\n")
    providers.configure_provider("custom", [sys.executable, str(script)])
    monkeypatch.setattr(gui, "_launch_operation", lambda _: None)
    previous_time = time.time() - 301
    with monkeypatch.context() as earlier:
        earlier.setattr("corinthos.provider_settings.time.time", lambda: previous_time)
        settings = eligible_provider()
        conversation = gui.conversation_open()
        queued = gui.conversation_send(conversation["conversation_id"], "hello", "custom")
    state = settings.read()
    observed = state["providers"]["codex"]["observation"]
    owners = []

    def probe(*args, **kwargs):
        owners.append(_OWNER.get())
        return observed

    monkeypatch.setattr(provider_service, "_adapter", lambda _: SimpleNamespace(probe=probe))
    with file_lock(tmp_path / "gui-owner.lock") as owner, native_owner(owner.fileno()):
        gui.perform(queued["operation_id"])
        assert owners == [owner.fileno()]
    final = gui._read_op(queued["operation_id"])
    assert final["status"] == "SUCCEEDED", final
    assert settings.read()["generation"] == state["generation"]
