# SPDX-License-Identifier: MPL-2.0
from types import SimpleNamespace

import pytest

from corinthos import gui, provider_service
from corinthos.application.service import invoke
from corinthos.errors import IntegrityError
from corinthos.provider_settings import ProviderSettings


def native(provider="codex"):
    return {
        "provider": provider,
        "installed": True,
        "entrypoint": "/native/provider",
        "command": ["native-provider"],
        "identity": "verified-binary",
        "error": None,
    }


def paid(**kwargs):
    return {
        "authenticated": True,
        "eligible": True,
        "plan": "pro",
        "models": [{"id": "account-model", "is_default": True}],
        "ordinary_usage_allowed": True,
        "usage": [],
        **kwargs,
    }


@pytest.fixture
def connection(monkeypatch):
    monkeypatch.setattr(
        provider_service, "discover", lambda provider, manual_path=None: native(provider)
    )
    monkeypatch.setattr(gui, "_launch_operation", lambda identity: None)
    monkeypatch.setattr(
        provider_service,
        "_adapter",
        lambda provider: SimpleNamespace(probe=lambda *args, **kwargs: paid()),
    )


def test_first_launch_has_no_preference_and_connection_is_asynchronous(connection):
    assert provider_service.get()["selected_provider"] is None
    queued = invoke("gui.provider.connect", {"provider": "codex"})["value"]
    assert queued["status"] == "STARTING"
    assert not provider_service.get()["project_access"]
    gui.perform(queued["operation_id"])
    assert gui._read_op(queued["operation_id"])["status"] == "SUCCEEDED"
    value = provider_service.get()
    assert value["project_access"]
    assert value["preferred_provider"] == "codex"
    assert value["tiers"]["High"]["model"] == "account-model"


def test_stale_worker_cannot_authenticate_replaced_selection(connection):
    old = provider_service.connect("codex")
    provider_service.connect("gemini")
    provider_service.perform(old["operation_id"], gui._read_op(old["operation_id"]))
    assert provider_service.get()["selected_provider"] == "gemini"
    assert not provider_service.get()["project_access"]


def test_quota_is_independent_of_paid_access_and_missing_usage_is_not_percentage(connection):
    queued = provider_service.connect("codex")
    settings = ProviderSettings()
    settings.observe("codex", settings.read()["generation"], paid(ordinary_usage_allowed=False))
    assert provider_service.get()["project_access"]
    assert provider_service.get()["usage"] == []
    with pytest.raises(IntegrityError, match="allowance"):
        provider_service.require_dispatch("codex")
    assert queued["operation_id"]


def test_unpaid_has_no_usage_bar_and_changed_binary_cannot_keep_access(connection, monkeypatch):
    queued = provider_service.connect("codex")
    provider_service.perform(queued["operation_id"], gui._read_op(queued["operation_id"]))
    monkeypatch.setattr(
        provider_service, "discover", lambda *args: {**native(), "identity": "changed"}
    )
    assert not provider_service.get()["project_access"]
    with pytest.raises(IntegrityError, match="changed"):
        provider_service.require_access()
    monkeypatch.setattr(provider_service, "discover", lambda *args: native())
    settings = ProviderSettings()
    settings.observe(
        "codex",
        settings.read()["generation"],
        paid(eligible=False, usage=[{"label": "Weekly", "used_percent": 20}]),
    )
    assert not provider_service.get()["project_access"]
    assert provider_service.get()["usage"] == []


def test_disconnect_keeps_preference_but_locks_projects(connection):
    queued = provider_service.connect("codex")
    provider_service.perform(queued["operation_id"], gui._read_op(queued["operation_id"]))
    value = provider_service.disconnect()
    assert value["preferred_provider"] == "codex"
    assert not value["project_access"]


def test_pending_first_connection_can_be_restored_without_preference(connection):
    operation = provider_service.connect("codex")
    value = provider_service.get()
    assert value["preferred_provider"] is None
    assert value["operation_id"] == operation["operation_id"]
    gui._change_op(operation["operation_id"], status="CANCELLED")
    assert provider_service.get()["operation_id"] is None


def test_gemini_low_recommendation_uses_flash_when_no_lite_model():
    models = [{"id": "gemini-pro", "is_default": True}, {"id": "gemini-flash", "is_default": False}]
    assert provider_service.recommendations("gemini", models)["Low"] == "gemini-flash"


def test_refresh_keeps_unchanged_account_generation_and_failure_locks(connection, monkeypatch):
    queued = provider_service.connect("codex")
    provider_service.perform(queued["operation_id"], gui._read_op(queued["operation_id"]))
    original = ProviderSettings().read()["generation"]
    refreshed = provider_service.refresh()
    assert ProviderSettings().read()["generation"] == original
    provider_service.perform(refreshed["operation_id"], gui._read_op(refreshed["operation_id"]))
    assert ProviderSettings().read()["generation"] == original

    def unavailable(*args, **kwargs):
        raise RuntimeError("Connection unavailable")

    monkeypatch.setattr(provider_service, "_adapter", lambda _: SimpleNamespace(probe=unavailable))
    failed = provider_service.refresh()
    with pytest.raises(RuntimeError, match="unavailable"):
        provider_service.perform(failed["operation_id"], gui._read_op(failed["operation_id"]))
    assert not provider_service.get()["project_access"]


def test_refresh_of_changed_account_invalidates_old_proof_until_reconnect(connection, monkeypatch):
    queued = provider_service.connect("codex")
    settings = ProviderSettings()
    generation = settings.read()["generation"]
    settings.observe("codex", generation, paid(account_id="original-account"))
    refreshed = provider_service.refresh()
    monkeypatch.setattr(
        provider_service,
        "_adapter",
        lambda _: SimpleNamespace(probe=lambda *a, **k: paid(account_id="changed-account")),
    )
    with pytest.raises(IntegrityError, match="account changed"):
        provider_service.perform(refreshed["operation_id"], gui._read_op(refreshed["operation_id"]))
    assert settings.read()["generation"] != generation
    assert not provider_service.get()["project_access"]
    assert queued["operation_id"]


def test_account_switch_during_admission_cannot_mix_proof_with_new_connection(
    connection, monkeypatch
):
    operation = provider_service.connect("codex")
    provider_service.perform(operation["operation_id"], gui._read_op(operation["operation_id"]))
    original = ProviderSettings.require_access

    def switched(settings, *args, **kwargs):
        access = original(settings, *args, **kwargs)
        settings.select("gemini")
        return access

    monkeypatch.setattr(ProviderSettings, "require_access", switched)
    with pytest.raises(IntegrityError, match="connection changed"):
        provider_service.require_dispatch("codex")
