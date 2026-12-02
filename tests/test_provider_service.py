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


@pytest.mark.parametrize("next_provider", ["codex", "gemini"])
def test_settings_dto_keeps_one_snapshot_when_connection_changes_after_read(
    connection, monkeypatch, next_provider
):
    settings = ProviderSettings()
    generation = settings.select("codex", "/native/provider", "verified-binary")["generation"]
    settings.observe(
        "codex", generation, paid(usage=[{"label": "Original window", "used_percent": 20}])
    )
    settings.set_tier("codex", "High", "account-model", generation=generation)
    original = ProviderSettings.read
    replacement = None

    def switch_after_read(current):
        nonlocal replacement
        snapshot = original(current)
        if replacement is None:
            replacement = current.select(next_provider, "/native/provider", "verified-binary")[
                "generation"
            ]
            current.observe(
                next_provider,
                replacement,
                paid(
                    plan="team",
                    models=[{"id": "replacement-model", "is_default": True}],
                    ordinary_usage_allowed=False,
                ),
            )
            current.set_tier(next_provider, "High", "replacement-model", generation=replacement)
        return snapshot

    monkeypatch.setattr(ProviderSettings, "read", switch_after_read)
    value = provider_service.get()
    assert value["account"]["generation"] == value["generation"] == generation
    assert value["selected_provider"] == value["account"]["provider"] == "codex"
    assert value["preferred_provider"] == "codex"
    assert value["account"]["plan"] == "pro"
    assert value["project_access"] and value["execution_allowed"]
    assert [model["id"] for model in value["models"]] == ["account-model"]
    assert value["tiers"]["High"]["model"] == "account-model"
    assert value["usage"][0]["label"] == "Original window"

    refreshed = provider_service.get()
    assert refreshed["account"]["generation"] == refreshed["generation"] == replacement
    assert refreshed["selected_provider"] == refreshed["account"]["provider"] == next_provider
    assert refreshed["account"]["plan"] == "team"
    assert [model["id"] for model in refreshed["models"]] == ["replacement-model"]
    assert refreshed["tiers"]["High"]["model"] == "replacement-model"
    assert refreshed["project_access"] and not refreshed["execution_allowed"]


@pytest.mark.parametrize("provider", ["claude", "codex", "gemini", "grok"])
@pytest.mark.parametrize("allowance", [True, False, None])
def test_settings_and_dispatch_agree_on_provider_allowance(connection, provider, allowance):
    settings = ProviderSettings()
    generation = settings.select(provider, "/native/provider", "verified-binary")["generation"]
    settings.observe(provider, generation, paid(ordinary_usage_allowed=allowance))
    permitted = allowance is True if provider == "codex" else allowance is not False
    value = provider_service.get()
    assert value["project_access"]
    assert value["execution_allowed"] is permitted
    if permitted:
        assert provider_service.require_dispatch(provider)["generation"] == generation
    else:
        with pytest.raises(IntegrityError, match="allowance"):
            provider_service.require_dispatch(provider)


@pytest.mark.parametrize("boundary", ["access", "dispatch"])
def test_same_generation_entitlement_loss_between_admission_reads_is_rejected(
    connection, monkeypatch, boundary
):
    settings = ProviderSettings()
    generation = settings.select("claude", "/native/provider", "verified-binary")["generation"]
    settings.observe("claude", generation, paid(ordinary_usage_allowed=None))
    if boundary == "access":
        original = ProviderSettings.require_access

        def lose_access(current, *args, **kwargs):
            access = original(current, *args, **kwargs)
            current.observe("claude", generation, paid(eligible=False, ordinary_usage_allowed=None))
            return access

        monkeypatch.setattr(ProviderSettings, "require_access", lose_access)
    else:
        original = provider_service.require_access

        def lose_access(*args, **kwargs):
            access = original(*args, **kwargs)
            settings.observe(
                "claude", generation, paid(eligible=False, ordinary_usage_allowed=None)
            )
            return access

        monkeypatch.setattr(provider_service, "require_access", lose_access)
    with pytest.raises(IntegrityError, match="verification required"):
        provider_service.require_dispatch("claude")


def test_manual_and_worker_verification_share_the_same_exclusion(connection, monkeypatch):
    from corinthos.errors import ConflictError
    from corinthos.filesystem import file_lock

    queued = provider_service.connect("codex")
    lock = ProviderSettings().catalog.home / "state/provider-refresh.lock"
    real_lock = provider_service._refresh_lock
    attempted = []

    def forbidden_probe(*args, **kwargs):
        pytest.fail("A verification probe cannot run while another refresh owns the lock.")

    def no_wait(path, cancelled):
        attempted.append(path)
        return file_lock(path, blocking=False)

    monkeypatch.setattr(
        provider_service, "_adapter", lambda _: SimpleNamespace(probe=forbidden_probe)
    )
    monkeypatch.setattr(provider_service, "_refresh_lock", no_wait)
    with real_lock(lock, lambda: False):
        with pytest.raises(ConflictError):
            provider_service.perform(queued["operation_id"], gui._read_op(queued["operation_id"]))
    assert attempted == [lock]


def test_initial_recommendation_cannot_overwrite_a_concurrent_manual_choice(
    connection, monkeypatch
):
    queued = provider_service.connect("codex")
    monkeypatch.setattr(
        provider_service,
        "_adapter",
        lambda _: SimpleNamespace(
            probe=lambda *args, **kwargs: paid(
                models=[{"id": "account-model", "is_default": True}, {"id": "manual-model"}]
            )
        ),
    )
    original = ProviderSettings.set_tier

    def choose_before_recommendation(current, provider, tier, model, effort=None, **kwargs):
        if tier == "High" and model == "account-model":
            original(current, provider, tier, "manual-model", generation=kwargs.get("generation"))
        return original(current, provider, tier, model, effort, **kwargs)

    monkeypatch.setattr(ProviderSettings, "set_tier", choose_before_recommendation)
    provider_service.perform(queued["operation_id"], gui._read_op(queued["operation_id"]))
    assert (
        ProviderSettings().read()["providers"]["codex"]["tiers"]["High"]["model"] == "manual-model"
    )
