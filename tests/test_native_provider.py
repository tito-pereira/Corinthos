# SPDX-License-Identifier: MPL-2.0
import json
import sys
from concurrent.futures import CancelledError
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from corinthos import provider_service, runtime, worker
from corinthos.analysis import analyze_project
from corinthos.engine.store import EngineStore
from corinthos.engine.workflow import CoreEngine
from corinthos.errors import ConflictError, IntegrityError
from corinthos.filesystem import read_json
from corinthos.native_provider import NativeProvider, result_schema
from corinthos.projects import ProjectCatalog
from corinthos.provider_adapters import codex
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
                "findings_json": json.dumps({"source:line": {"observed": [True, None, 7]}}),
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
    assert result["findings"] == {"source:line": {"observed": [True, None, 7]}}
    assert calls[0][0]["action_receipts"] == request()["action_receipts"]
    assert calls[0][1] == "account-model"
    assert "tasks" in calls[0][2]["schema"]["properties"]


@pytest.mark.parametrize("provider", ["codex", "claude", "gemini", "grok"])
@pytest.mark.parametrize("status", ["blocked", "changes-needed"])
@pytest.mark.parametrize("stage,field", [("create-steps-list", "tasks"), ("add-group", "groups")])
def test_native_failed_planning_is_retained_by_core_without_proposals(
    tmp_path, monkeypatch, provider, status, stage, field
):
    configured(provider)
    root = tmp_path / "project"
    root.mkdir()
    store = EngineStore.initialize(root)
    idea = store.add("idea", title="Owner goal", description="Preserve the original goal")
    group = store.add("group", idea_id=idea["id"], title="Group", worktree=str(root))
    findings = {"arbitrary/path:17": {"evidence": ["Observed defect", 3, 0.5, True, None]}}
    native_result = {
        "status": status,
        "report": "Cannot plan until the concrete defect is addressed.",
        "instructions": "Supply the missing acceptance criteria.",
        "findings_json": json.dumps(findings),
        field: [],
    }
    monkeypatch.setattr(
        provider_service,
        "_adapter",
        lambda _: SimpleNamespace(complete=lambda *a, **k: {"structured_output": native_result}),
    )
    with CoreEngine(root) as engine:
        engine._provider_name = provider
        identifiers = {"group_id": group["id"]} if field == "tasks" else {"idea_id": idea["id"]}
        prepared = engine.context(stage, **identifiers)
        response = NativeProvider(provider).run(prepared, root)
        retained = engine.result(prepared["request_id"], response)
        assert retained["status"] == status
        assert retained["report"] == native_result["report"]
        assert retained["instructions"] == native_result["instructions"]
        assert retained["findings"] == findings
        assert field not in retained and "findings_json" not in retained
        assert json.loads(engine._request(prepared["request_id"])["response"]) == retained
        assert json.loads(engine._request(prepared["request_id"])["payload"]) == prepared
        assert engine.result(prepared["request_id"], retained) == retained
    assert store.list("task") == []
    assert store.list("group") == [group]
    assert store.get("idea", idea["id"]) == idea
    assert native_result[field] == [] and "findings_json" in native_result


@pytest.mark.parametrize("status", ["blocked", "changes-needed"])
@pytest.mark.parametrize("stage,field", [("create-steps-list", "tasks"), ("add-group", "groups")])
def test_native_failed_planning_rejects_nonempty_proposals(
    tmp_path, monkeypatch, status, stage, field
):
    configured()
    monkeypatch.setattr(
        provider_service,
        "_adapter",
        lambda _: SimpleNamespace(
            complete=lambda *a, **k: {
                "structured_output": {
                    "status": status,
                    "report": "Needs input",
                    field: [{"title": "Unexpected proposal"}],
                }
            }
        ),
    )
    with pytest.raises(ValueError, match="proposals.*successful"):
        NativeProvider("codex").run(request(stage), tmp_path)


@pytest.mark.parametrize("status", ["success", "blocked", "changes-needed"])
@pytest.mark.parametrize("findings", [None, ["evidence", False], {"source:line": {"actual": 7}}])
def test_native_retains_backend_findings_and_omits_nullable_codec_placeholder(
    tmp_path, monkeypatch, status, findings
):
    configured()
    monkeypatch.setattr(
        provider_service,
        "_adapter",
        lambda _: SimpleNamespace(
            complete=lambda *a, **k: {
                "structured_output": {
                    "status": status,
                    "report": "Observed result",
                    "findings": findings,
                    "findings_json": None,
                }
            }
        ),
    )
    response = NativeProvider("codex").run(request(), tmp_path)
    assert "findings" in response and response["findings"] == findings
    assert "findings_json" not in response


@pytest.mark.parametrize("encoded", ["{invalid", 7, " " * 1_000_001])
def test_native_rejects_invalid_or_unbounded_encoded_findings(tmp_path, monkeypatch, encoded):
    configured()
    monkeypatch.setattr(
        provider_service,
        "_adapter",
        lambda _: SimpleNamespace(
            complete=lambda *a, **k: {
                "structured_output": {
                    "status": "success",
                    "report": "Observed result",
                    "findings_json": encoded,
                }
            }
        ),
    )
    with pytest.raises(ValueError):
        NativeProvider("codex").run(request(), tmp_path)


def test_native_rejects_conflicting_findings_representations(tmp_path, monkeypatch):
    configured()
    monkeypatch.setattr(
        provider_service,
        "_adapter",
        lambda _: SimpleNamespace(
            complete=lambda *a, **k: {
                "structured_output": {
                    "status": "blocked",
                    "report": "Needs input",
                    "findings": {"source": "original evidence"},
                    "findings_json": json.dumps({"source": "different evidence"}),
                }
            }
        ),
    )
    with pytest.raises(ValueError, match="findings fields disagree"):
        NativeProvider("codex").run(request(), tmp_path)


def test_native_schema_can_encode_arbitrary_json_with_strict_required_nullable_field():
    for stage in ("implement-feature", "add-group", "create-steps-list"):
        schema = result_schema(stage)
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == set(schema["properties"])
        assert schema["properties"]["findings_json"] == {
            "type": ["string", "null"],
            "maxLength": 1_000_000,
        }


def test_codex_source_analysis_is_read_only_and_ordinary_work_inherits_native_policy(
    tmp_path, monkeypatch
):
    configured()
    source = tmp_path / "source"
    source.mkdir()
    (source / "README.md").write_text("# Owner source\n", encoding="utf-8")
    project = ProjectCatalog(tmp_path / "corinthos").create("Example", repository=source)
    calls = []

    def run_native(command, prompt, cwd, **kwargs):
        calls.append((command, cwd))
        return "\n".join(
            json.dumps(event)
            for event in (
                {
                    "type": "item.completed",
                    "item": {
                        "type": "agent_message",
                        "text": json.dumps({"status": "success", "report": "Analyzed source"}),
                    },
                },
                {"type": "turn.completed"},
            )
        )

    monkeypatch.setattr(codex, "run_native", run_native)
    provider = NativeProvider("codex")
    result = analyze_project(project, "codex", native_context=provider.capture_data)
    assert result["metadata"]["repository"] == str(source)
    assert "Analyzed source" in result["documents"]["ANALYSIS.md"]
    provider.run(request(), source)
    analysis_command, analysis_cwd = calls[0]
    ordinary_command, ordinary_cwd = calls[1]
    assert analysis_cwd == str(source) and ordinary_cwd == source
    assert analysis_command[analysis_command.index("--sandbox") + 1] == "read-only"
    assert "--sandbox" not in ordinary_command
    assert all("--ask-for-approval" not in command for command, _ in calls)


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
