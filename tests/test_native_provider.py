# SPDX-License-Identifier: MPL-2.0
import json
import sys
from concurrent.futures import CancelledError
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from corinthos import provider_service, runtime, worker
from corinthos.errors import ConflictError, IntegrityError
from corinthos.filesystem import read_json
from corinthos.native_provider import NativeProvider
from corinthos.provider_discovery import discover
from corinthos.provider_settings import ProviderSettings
from corinthos.workspace import initialize


def configured(provider="codex"):
    settings = ProviderSettings()
    native = discover(provider, sys.executable)
    state = settings.select(provider, native["entrypoint"], native["identity"])
    observed = {
        "authenticated": True,
        "eligible": True,
        "plan": "pro",
        "account_id": "account-fixture",
        "models": [{"id": "account-model"}, {"id": "replacement-model"}],
        "ordinary_usage_allowed": True,
        "usage": [],
    }
    settings.observe(provider, state["generation"], observed)
    for tier in ("High", "Medium", "Low"):
        settings.set_tier(provider, tier, "account-model")
    return settings, observed


def request(stage="implement-feature"):
    return {
        "stage": stage,
        "model_potency": "High",
        "requested_model": "account-model",
        "requested_reasoning_effort": None,
        "instructions": "Use supplied project context",
        "action_receipts": {"ponytail.load": {"binding": "retained"}},
    }


@pytest.mark.parametrize("provider", ["codex", "claude", "gemini", "grok"])
def test_native_phase_preserves_planning_fields_and_real_model_usage(
    tmp_path, monkeypatch, provider
):
    configured(provider)
    calls = []

    def complete(command, prompt, cwd, model, **kwargs):
        calls.append((json.loads(prompt.split("\n\nRequest:\n", 1)[1]), model, kwargs))
        return {
            "text": "",
            "structured_output": {
                "status": "success",
                "report": "Planned",
                "instructions": None,
                "tasks": [{"title": "Task", "description": "Do it", "acceptance": "Tests pass"}],
            },
            "usage": {"input_tokens": 30, "output_tokens": 4},
            "model": "reported-model",
        }

    monkeypatch.setattr(provider_service, "_adapter", lambda _: SimpleNamespace(complete=complete))
    result = NativeProvider(provider).run(request("create-steps-list"), tmp_path)
    assert result["tasks"][0]["acceptance"] == "Tests pass"
    assert result["model"] == "reported-model"
    assert result["usage"]["input_tokens"] == 30
    assert calls[0][0]["action_receipts"] == request()["action_receipts"]
    assert calls[0][1] == "account-model"
    assert "tasks" in calls[0][2]["schema"]["properties"]


def test_account_or_model_change_cannot_retarget_admitted_phase(tmp_path, monkeypatch):
    settings, _ = configured()
    calls = []
    monkeypatch.setattr(
        provider_service,
        "_adapter",
        lambda _: SimpleNamespace(complete=lambda *a, **k: calls.append(a)),
    )
    provider = NativeProvider("codex")
    settings.set_tier("codex", "High", "replacement-model")
    with pytest.raises(IntegrityError, match="model"):
        provider.run(request(), tmp_path)
    assert calls == []
    settings.set_tier("codex", "High", "account-model")
    settings.select("gemini")
    with pytest.raises(IntegrityError, match="verification|connection"):
        provider.run(request(), tmp_path)
    assert calls == []


def test_worker_refreshes_expired_proof_without_retargeting_generation(tmp_path, monkeypatch):
    monkeypatch.setattr("corinthos.provider_settings.time.time", lambda: 1000)
    settings, observed = configured()
    provider = NativeProvider("codex")
    generation = settings.read()["generation"]
    monkeypatch.setattr("corinthos.provider_settings.time.time", lambda: 1301)
    calls = []
    monkeypatch.setattr(
        provider_service,
        "_adapter",
        lambda _: SimpleNamespace(
            probe=lambda *a, **k: observed,
            complete=lambda *a, **k: (
                calls.append(k)
                or {
                    "text": "done",
                    "structured_output": {
                        "status": "success",
                        "report": "Done",
                        "instructions": None,
                    },
                    "usage": None,
                    "model": None,
                }
            ),
        ),
    )
    assert provider.run(request(), tmp_path)["status"] == "success"
    assert settings.read()["generation"] == generation
    assert len(calls) == 1


def test_waiting_for_another_account_refresh_remains_cancellable(tmp_path, monkeypatch):
    monkeypatch.setattr("corinthos.provider_settings.time.time", lambda: 1000)
    configured()
    provider = NativeProvider("codex")
    monkeypatch.setattr("corinthos.provider_settings.time.time", lambda: 1301)
    attempts = []

    @contextmanager
    def busy(*args, **kwargs):
        attempts.append(1)
        raise ConflictError("Refresh is owned")
        yield

    monkeypatch.setattr("corinthos.filesystem.file_lock", busy)
    monkeypatch.setattr(provider_service, "file_lock", busy, raising=False)
    with pytest.raises(CancelledError):
        provider.run(request(), tmp_path, cancelled=lambda: bool(attempts))


def test_queued_engine_context_refreshes_expired_proof_before_reentering_execution(
    tmp_path, monkeypatch
):
    from corinthos.engine import api
    from corinthos.engine.store import EngineStore

    monkeypatch.setattr("corinthos.provider_settings.time.time", lambda: 1000)
    settings, observed = configured()
    captured = NativeProvider("codex").capture_data
    root = tmp_path / "project"
    root.mkdir()
    EngineStore.initialize(root)
    monkeypatch.setattr("corinthos.provider_settings.time.time", lambda: 1301)
    monkeypatch.setattr(
        provider_service, "_adapter", lambda _: SimpleNamespace(probe=lambda *a, **k: observed)
    )
    seen = []

    class Engine:
        def __init__(self, root):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def run_groups(self, group_ids, provider, **kwargs):
            seen.append(provider.capture_data)
            return {"status": "success"}

    monkeypatch.setattr("corinthos.engine.workflow.CoreEngine", Engine)
    assert api.execute(root, ["chosen"], "codex", native_context=captured)["status"] == "success"
    assert settings.read()["generation"] == captured["binding"]["generation"]
    assert seen == [captured]


@pytest.mark.parametrize("provider", ["codex", "claude", "gemini", "grok"])
def test_plain_native_conversation_uses_captured_model(tmp_path, monkeypatch, provider):
    settings, _ = configured(provider)
    captured = NativeProvider.capture(provider, "Medium")
    monkeypatch.setattr(
        provider_service,
        "_adapter",
        lambda _: SimpleNamespace(
            complete=lambda *a, **k: {
                "text": "Native answer",
                "structured_output": None,
                "usage": None,
                "model": None,
            }
        ),
    )
    result = NativeProvider.from_capture(captured).text("Question", tmp_path)
    assert result["text"] == "Native answer"
    settings.set_tier(provider, "Medium", "replacement-model")
    with pytest.raises(IntegrityError, match="model"):
        NativeProvider.from_capture(captured).text("Question", tmp_path)


def test_native_conversation_worker_keeps_owned_output_and_admitted_model(tmp_path, monkeypatch):
    settings, _ = configured()
    root = tmp_path / "project"
    initialize(root)
    monkeypatch.setattr(runtime.subprocess, "Popen", lambda *a, **k: None)
    observed = []

    def complete(command, prompt, cwd, model, **kwargs):
        observed.append((model, kwargs["owner_fd"], str(cwd)))
        return {
            "text": "Native worker answer",
            "structured_output": None,
            "usage": {"input_tokens": 9},
            "model": None,
        }

    monkeypatch.setattr(provider_service, "_adapter", lambda _: SimpleNamespace(complete=complete))
    run = runtime.start(root, "conversation", provider="codex", prepared_prompt="Question")
    target = runtime._run_directory(root, run["run_id"])
    request_data = read_json(target / "request.json")
    assert request_data["native"]["tiers"]["Medium"]["model"] == "account-model"
    worker.execute(root, run["run_id"])
    assert runtime.get(root, run["run_id"])["status"] == "SUCCEEDED"
    assert (target / "output.txt").read_text() == "Native worker answer"
    assert observed[0][0] == "account-model" and isinstance(observed[0][1], int)
    assert observed[0][2] == run["workspace"]
    assert read_json(target / "native-result.json")["model"] is None
    queued = runtime.start(
        root, "conversation", provider="codex", prepared_prompt="Another question"
    )
    settings.set_tier("codex", "Medium", "replacement-model")
    worker.execute(root, queued["run_id"])
    assert runtime.get(root, queued["run_id"])["status"] == "FAILED"
    assert len(observed) == 1
