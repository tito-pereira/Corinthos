# SPDX-License-Identifier: MPL-2.0
"""Installed resources must deliver the declared guidance and workflow actions."""

import hashlib
import json
from importlib.resources import files

REASONING_STAGES = (
    "create-steps-list",
    "create-feature",
    "implement-feature",
    "review-feature",
    "guide-feature",
    "code-updater",
    "docs-updater",
    "codemaster",
)


def test_bundled_capability_assets_match_inventory():
    root = files("corinthos.resources").joinpath("core_tooling")
    manifest = json.loads(root.joinpath("manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == 1
    assert manifest["ponytail"]["version"] == "5.3.3"
    assert manifest["ponytail"]["main"]["sha256"] == (
        "f18008471528f0adde90a560d053f85935eed5cee26c447b7177ad24472bcf32"
    )
    assert manifest["ponytail"]["review"]["sha256"] == (
        "affa0eedca467b58699fafbea28f6f85352aa3e7f23785964bf42f029a291504"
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
        "add-group",
        "rmv-group",
        "add-decision",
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
