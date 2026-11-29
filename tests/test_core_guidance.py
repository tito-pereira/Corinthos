# SPDX-License-Identifier: MPL-2.0
import hashlib
import json

import pytest

from corinthos.core_tooling import GuidanceLoader, ToolingError


def resources(tmp_path):
    for name, text in (("main.md", "Complete engineering guidance"), ("review.md", "Review only")):
        (tmp_path / name).write_text(text, encoding="utf-8")
    manifest = {"schema_version": 1, "ponytail": {"version": "5.3.3"}}
    for key, name in (("main", "main.md"), ("review", "review.md")):
        manifest["ponytail"][key] = {
            "path": name,
            "sha256": hashlib.sha256((tmp_path / name).read_bytes()).hexdigest(),
        }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return tmp_path


def test_review_loads_actual_bodies_and_reports_delivery(tmp_path):
    loaded = GuidanceLoader(resources(tmp_path)).load("review-feature")
    assert "Complete engineering guidance" in loaded["instructions"]
    assert "Review only" in loaded["instructions"]
    assert loaded["receipt"]["kind"] == "instructions-loaded"
    assert len(loaded["receipt"]["assets"]) == 2
    assert loaded["receipt"]["load_id"]


def test_changed_resource_cannot_report_loaded(tmp_path):
    root = resources(tmp_path)
    (root / "main.md").write_text("Unexpected replacement", encoding="utf-8")
    with pytest.raises(ToolingError, match="digest"):
        GuidanceLoader(root).load()


def test_manifest_cannot_load_files_outside_resource_root(tmp_path):
    root = resources(tmp_path)
    manifest = json.loads((root / "manifest.json").read_text())
    manifest["ponytail"]["main"]["path"] = "../other.md"
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ToolingError, match="path"):
        GuidanceLoader(root).load()
