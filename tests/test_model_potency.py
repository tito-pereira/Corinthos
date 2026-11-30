# SPDX-License-Identifier: MPL-2.0
import sys

import pytest

from corinthos.engine.provider import CommandProvider
from corinthos.model_potency import model_selection


def test_provider_specific_mapping_and_skill_override(tmp_path):
    (tmp_path / "AGENTS.md").write_text("High: coding-large\nMedium: coding-small\nLow:\n")
    (tmp_path / "CLAUDE.md").write_text("High: review-large\nMedium:\nLow:\n")
    assert (
        model_selection(tmp_path, "review-feature", {"model_potency": "High"}, "claude")[
            "requested_model"
        ]
        == "review-large"
    )
    result = model_selection(
        tmp_path,
        "implement-feature",
        {"model_potency": "High"},
        "codex",
        "---\nModel Potency: Medium\n---\n",
    )
    assert result["model_potency"] == "Medium"
    assert result["requested_model"] == "coding-small"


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


def test_invalid_tier_or_duplicate_mapping_is_not_guessed(tmp_path):
    with pytest.raises(ValueError, match="potency"):
        model_selection(tmp_path, "review-feature", {"model_potency": "Ultra"})
    (tmp_path / "AGENTS.md").write_text("High: first\nHigh: second\n")
    with pytest.raises(ValueError, match="mapping"):
        model_selection(tmp_path, "review-feature", {"model_potency": "High"})


def test_command_adapter_passes_selected_model_as_an_argument(tmp_path):
    script = tmp_path / "adapter.py"
    script.write_text(
        "import json,sys\nr=json.load(sys.stdin)\n"
        "assert sys.argv[1] == r['requested_model']\n"
        "print(json.dumps({'status':'success','report':'Selected model passed','model':sys.argv[1]}))\n"
    )
    provider = CommandProvider([sys.executable, str(script), "{model}"])
    result = provider.run({"requested_model": "selected-model"}, tmp_path)
    assert result["model"] == "selected-model"
