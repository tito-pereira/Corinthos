# SPDX-License-Identifier: MPL-2.0
import json

import pytest

from corinthos.errors import IntegrityError
from corinthos.projects import ProjectCatalog
from corinthos.provider_settings import ProviderSettings


def observation(*, eligible=True, authenticated=True, models=None, **extra):
    return {
        "authenticated": authenticated,
        "eligible": eligible,
        "plan": "paid" if eligible else None,
        "account_id": None,
        "models": models
        if models is not None
        else [
            {
                "id": "coding-model",
                "label": "Coding model",
                "reasoning_efforts": ["low", "high"],
                "default_effort": "low",
                "is_default": True,
            }
        ],
        "ordinary_usage_allowed": None,
        "usage": [],
        **extra,
    }


def connect(settings, provider="codex", **kwargs):
    selected = settings.select(provider)
    assert settings.observe(provider, selected["generation"], observation(**kwargs))
    return selected["generation"]


def test_fresh_settings_do_not_select_provider_or_erase_existing_projects(tmp_path):
    catalog = ProjectCatalog(tmp_path)
    with catalog._connect() as db:
        db.execute("INSERT INTO projects VALUES('saved-id','saved-root','Saved','2026-12-01')")
        db.execute("INSERT INTO settings VALUES('unrelated','keep me')")
    settings = ProviderSettings(tmp_path)
    value = settings.read()
    assert value["preferred_provider"] is None
    assert value["selected_provider"] is None
    assert set(value["providers"]) == {"claude", "codex", "gemini", "grok"}
    assert not settings.access()["project_access"]
    with catalog._connect() as db:
        assert db.execute("SELECT name FROM projects").fetchone()[0] == "Saved"
        assert (
            db.execute("SELECT value FROM settings WHERE key='unrelated'").fetchone()[0]
            == "keep me"
        )


def test_only_authenticated_connection_is_remembered_and_free_account_stays_locked(tmp_path):
    settings = ProviderSettings(tmp_path)
    selected = settings.select("claude")
    assert settings.read()["preferred_provider"] is None
    assert settings.observe(
        "claude", selected["generation"], observation(authenticated=False, eligible=None)
    )
    assert settings.read()["preferred_provider"] is None
    connect(settings, "codex", eligible=False)
    restored = ProviderSettings(tmp_path)
    assert restored.read()["preferred_provider"] == "codex"
    assert restored.access()["state"] == "ineligible"
    assert not restored.access()["project_access"]
    restored.disconnect()
    assert restored.read()["preferred_provider"] == "codex"
    assert restored.read()["selected_provider"] is None
    assert not restored.access()["project_access"]


def test_late_connection_response_cannot_unlock_a_different_provider(tmp_path):
    settings = ProviderSettings(tmp_path)
    old = settings.select("codex")["generation"]
    latest = settings.select("gemini")["generation"]
    assert old != latest
    assert settings.observe("codex", old, observation()) is False
    assert settings.read()["selected_provider"] == "gemini"
    assert settings.read()["preferred_provider"] is None
    assert not settings.access()["project_access"]


def test_model_update_is_bound_to_connection_inside_sqlite_transaction(tmp_path):
    settings = ProviderSettings(tmp_path)
    old = connect(settings)
    connect(settings)
    with pytest.raises(IntegrityError, match="connection changed"):
        settings.set_tier("codex", "High", "coding-model", generation=old)
    assert settings.read()["providers"]["codex"]["tiers"]["High"]["model"] is None


def test_paid_proof_expires_after_five_minutes_and_unknown_is_not_free(tmp_path, monkeypatch):
    monkeypatch.setattr("corinthos.provider_settings.time.time", lambda: 1000)
    settings = ProviderSettings(tmp_path)
    connect(settings)
    assert settings.access(now=1299.9)["project_access"]
    assert settings.require_access(now=1299.9)["state"] == "paid"
    assert settings.access(now=1300)["state"] == "stale"
    assert not settings.access(now=999)["project_access"]
    with pytest.raises(IntegrityError, match="verification"):
        settings.require_access(now=1300)
    connect(settings, eligible=None)
    assert settings.access()["state"] == "unknown"
    assert not settings.access()["project_access"]


def test_one_catalog_model_can_fill_all_tiers_and_manual_choices_survive_refresh(tmp_path):
    settings = ProviderSettings(tmp_path)
    connect(settings)
    for tier in ("High", "Medium", "Low"):
        settings.set_tier("codex", tier, "coding-model", "high")
        assert settings.resolve_tier("codex", tier) == {
            "model": "coding-model",
            "reasoning_effort": "high",
        }
    connect(settings)
    assert settings.resolve_tier("codex", "High")["model"] == "coding-model"
    connect(settings, models=[])
    assert settings.read()["providers"]["codex"]["tiers"]["High"]["model"] == "coding-model"
    assert settings.resolve_tier("codex", "High") is None
    with pytest.raises(IntegrityError, match="model"):
        settings.set_tier("codex", "High", "retired-model")


def test_tiers_require_catalog_supported_models_and_effort(tmp_path):
    settings = ProviderSettings(tmp_path)
    connect(settings)
    with pytest.raises(IntegrityError, match="model"):
        settings.set_tier("codex", "Medium", "invented")
    with pytest.raises(IntegrityError, match="effort"):
        settings.set_tier("codex", "Medium", "coding-model", "extreme")
    with pytest.raises(IntegrityError, match="potency"):
        settings.set_tier("codex", "Ultra", "coding-model")


def test_only_sanitized_observations_are_persisted_and_quota_does_not_change_paid_plan(tmp_path):
    settings = ProviderSettings(tmp_path)
    connect(
        settings,
        ordinary_usage_allowed=False,
        api_key="NEVER_STORE_THIS",
        credentials={"token": "NEVER_STORE_THIS_EITHER"},
        usage=[{"label": "Five hours", "used_percent": 100, "window_minutes": 300}],
    )
    assert settings.access()["project_access"]
    assert settings.access()["state"] == "paid"
    with settings.catalog._connect() as db:
        text = db.execute("SELECT value FROM settings WHERE key=?", (settings.key,)).fetchone()[0]
    assert "NEVER_STORE_THIS" not in text
    assert json.loads(text)["providers"]["codex"]["observation"]["ordinary_usage_allowed"] is False


@pytest.mark.parametrize(
    "change",
    [
        {"authenticated": False, "eligible": True},
        {"eligible": "yes"},
        {"models": [{"id": "same"}, {"id": "same"}]},
        {"usage": [{"label": "Invalid", "used_percent": 120}]},
        {"models": [{"id": str(index)} for index in range(101)]},
    ],
)
def test_malformed_provider_observation_never_unlocks_projects(tmp_path, change):
    settings = ProviderSettings(tmp_path)
    generation = settings.select("codex")["generation"]
    with pytest.raises(IntegrityError):
        settings.observe("codex", generation, observation(**change))
    assert not settings.access()["project_access"]
