# SPDX-License-Identifier: MPL-2.0
"""Installed resources must deliver the declared guidance and workflow actions."""

import hashlib
import json
from importlib.resources import files

REASONING_STAGES = (
    "analyze-project",
    "add-group",
    "create-steps-list",
    "create-feature",
    "implement-feature",
    "review-feature",
    "guide-feature",
    "code-updater",
    "docs-updater",
    "codemaster",
)

TARGET_SKILLS = {
    "analyze-project",
    "get-ideas",
    "get-groups",
    "add-group",
    "rmv-group",
    "add-decision",
    "rmv-decision",
    "create-steps-list",
    "codemaster",
    "orchestrator",
    "auto-code",
    "create-feature",
    "implement-feature",
    "review-feature",
    "guide-feature",
    "validate-feature",
    "code-updater",
    "docs-updater",
    "clean-reports",
    "create-project",
    "import-project",
}


def test_target_skill_inventory_and_approved_potency_defaults():
    root = files("corinthos.resources")
    skills = root.joinpath("blueprint/.agents/skills")
    assert {item.name for item in skills.iterdir() if item.joinpath("SKILL.md").is_file()} == (
        TARGET_SKILLS
    )
    stages = json.loads(root.joinpath("workflows/cor3.json").read_text())["stages"]
    high = set(REASONING_STAGES) - {"docs-updater"}
    for name in TARGET_SKILLS:
        content = skills.joinpath(name, "SKILL.md").read_text(encoding="utf-8")
        potency = (
            "High" if name in high else "Medium" if name in {"docs-updater", "add-decision"} else ""
        )
        assert f"Model Potency:{' ' + potency if potency else ''}\n" in content
        assert stages[name]["model_potency"] == (potency or None)
        if not potency:
            assert stages[name]["deterministic"] is True
    for name in ("ponytail/SKILL.md", "ponytail/review/SKILL.md"):
        guidance = root.joinpath("core_tooling", name).read_text(encoding="utf-8")
        assert "Model Potency:\n" in guidance


def test_bundled_capability_assets_match_inventory():
    root = files("corinthos.resources").joinpath("core_tooling")
    manifest = json.loads(root.joinpath("manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == 1
    assert manifest["ponytail"]["version"] == "5.3.3"
    assert manifest["ponytail"]["main"]["sha256"] == (
        "13f8b3c28f0ce19113b7a160f21d8c28d162fb5506c9cc851bf4d5863babe693"
    )
    assert manifest["ponytail"]["review"]["sha256"] == (
        "129a160b2dcebbe82a63008e32602ab7357d992b12965e1e74b6073ce430f60a"
    )
    assert manifest["graphify"]["distribution"] == "graphifyy"
    assert manifest["graphify"]["version"] == "0.9.102"
    assert {asset["kind"] for asset in manifest["assets"]} >= {"guidance", "license"}
    for asset in manifest["assets"]:
        assert not asset["path"].startswith("/") and ".." not in asset["path"].split("/")
        content = root.joinpath(asset["path"]).read_bytes()
        assert hashlib.sha256(content).hexdigest() == asset["sha256"]
    for name in ("main", "review"):
        selected = manifest["ponytail"][name]
        assert selected in [
            {"path": asset["path"], "sha256": asset["sha256"]}
            for asset in manifest["assets"]
            if asset["kind"] == "guidance"
        ]
    names = {asset["path"] for asset in manifest["assets"]}
    assert names >= {
        "licenses/ponytail/LICENSE",
        "licenses/graphify/LICENSE",
        "licenses/graphify/LICENSE-MIT",
        "licenses/graphify/NOTICE",
    }


def test_selected_skills_explicitly_require_actual_core_actions():
    root = files("corinthos.resources")
    manifest = json.loads(root.joinpath("workflows/cor3.json").read_text(encoding="utf-8"))
    for stage in REASONING_STAGES:
        settings = manifest["stages"][stage]
        assert settings["guidance_mode"] == "full"
        assert settings["required_actions"] == ["ponytail.load", "graph.ensure", "graph.query"]
        content = root.joinpath(f"blueprint/.agents/skills/{stage}/SKILL.md").read_text(
            encoding="utf-8"
        )
        assert "## Required Actions" in content
        for action in settings["required_actions"]:
            assert f"`{action}`" in content
        assert f"--stage {stage}" in content
        assert "task-improvement.md" not in content
    for stage in (
        "get-ideas",
        "get-groups",
        "rmv-group",
        "rmv-decision",
    ):
        assert manifest["stages"][stage]["required_actions"] == []
        assert manifest["stages"][stage]["deterministic"] is True


def test_review_guidance_is_a_complete_instruction_body():
    root = files("corinthos.resources").joinpath("core_tooling")
    review = root.joinpath("ponytail/review/SKILL.md").read_text(encoding="utf-8")
    assert "## 1. Understand first" in review
    assert "## 4. Output" in review
    assert "Lists findings, changes no code." in review
