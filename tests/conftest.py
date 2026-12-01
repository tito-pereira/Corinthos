# SPDX-License-Identifier: MPL-2.0
"""Keep all disposable runtime and navigation state inside the test directory."""

import pytest


@pytest.fixture(autouse=True)
def isolated_user_state(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "user"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "user"))


@pytest.fixture
def eligible_provider(isolated_user_state):
    """Existing offline behavior tests assume an already verified local account."""
    import sys

    from corinthos.provider_discovery import discover
    from corinthos.provider_settings import ProviderSettings

    def configure():
        settings = ProviderSettings()
        native = discover("codex", sys.executable)
        generation = settings.select("codex", native["entrypoint"], native["identity"])[
            "generation"
        ]
        settings.observe(
            "codex",
            generation,
            {
                "authenticated": True,
                "eligible": True,
                "plan": "pro",
                "models": [{"id": "fixture-model"}],
                "ordinary_usage_allowed": True,
                "usage": [],
            },
        )
        return settings

    configure()
    return configure
