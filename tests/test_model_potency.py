# SPDX-License-Identifier: MPL-2.0
import sys

import pytest

from corinthos.engine.provider import CommandProvider
from corinthos.model_potency import model_selection
from corinthos.provider_settings import ProviderSettings


def _configure(provider, mappings):
    settings = ProviderSettings()
    generation = settings.select(provider)["generation"]
    settings.observe(
        provider,
        generation,
        {
            "authenticated": True,
            "eligible": True,
            "models": [{"id": model} for model in set(mappings.values())],
        },
    )
    for tier, model in mappings.items():
        settings.set_tier(provider, tier, model)


def test_sqlite_model_defaults_override_project_markdown_and_skill_selects_tier(tmp_path):
    (tmp_path / "AGENTS.md").write_text("High: unwanted-project-model\nMedium: unwanted-small\n")
    (tmp_path / "CLAUDE.md").write_text("High: unwanted-claude-model\n")
    _configure("claude", {"High": "review-large"})
    assert (
        model_selection(tmp_path, "review-feature", {"model_potency": "High"}, "claude")[
            "requested_model"
        ]
        == "review-large"
    )
    _configure("codex", {"High": "coding-large", "Medium": "coding-small"})
    result = model_selection(
        tmp_path,
        "implement-feature",
        {"model_potency": "High"},
        "codex",
        "---\nModel Potency: Medium\n---\n",
    )
    assert result["model_potency"] == "Medium"
    assert result["requested_model"] == "coding-small"
    assert result["model_selection"] == "sqlite-default"


def test_unassigned_mapping_is_explicit_and_python_skips_model(tmp_path):
    (tmp_path / "AGENTS.md").write_text("High:\nMedium:\nLow:\n")
    result = model_selection(tmp_path, "review-feature", {"model_potency": "High"})
    assert result["requested_model"] is None
    assert result["model_selection"] == "provider-default-unmapped"
    assert model_selection(tmp_path, "get-ideas", {"deterministic": True}) == {
        "model_potency": None,
        "requested_model": None,
        "model_selection": "deterministic",
    }


def test_invalid_skill_potency_is_rejected_but_project_mapping_is_not_read(tmp_path):
    with pytest.raises(ValueError, match="potency"):
        model_selection(tmp_path, "review-feature", {"model_potency": "Ultra"})
    (tmp_path / "AGENTS.md").write_text("High: first\nHigh: second\n")
    result = model_selection(tmp_path, "review-feature", {"model_potency": "High"}, "codex")
    assert result["requested_model"] is None
    assert result["model_selection"] == "provider-default-unmapped"


def test_sqlite_reasoning_effort_is_separate_from_logical_model_potency(tmp_path):
    settings = ProviderSettings()
    generation = settings.select("codex")["generation"]
    settings.observe(
        "codex",
        generation,
        {
            "authenticated": True,
            "eligible": True,
            "models": [{"id": "coding-model", "reasoning_efforts": ["low", "high"]}],
        },
    )
    settings.set_tier("codex", "Medium", "coding-model", "high")
    result = model_selection(tmp_path, "implement-feature", {"model_potency": "Medium"}, "codex")
    assert result["model_potency"] == "Medium"
    assert result["requested_reasoning_effort"] == "high"


def test_command_adapter_passes_selected_model_as_an_argument(tmp_path, eligible_provider):
    script = tmp_path / "adapter.py"
    script.write_text(
        "import json,sys\nr=json.load(sys.stdin)\n"
        "assert sys.argv[1] == r['requested_model']\n"
        "print(json.dumps({'status':'success','report':'Selected model passed','model':sys.argv[1]}))\n"
    )
    provider = CommandProvider([sys.executable, str(script), "{model}"])
    result = provider.run({"requested_model": "selected-model"}, tmp_path)
    assert result["model"] == "selected-model"
