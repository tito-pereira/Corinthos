# SPDX-License-Identifier: MPL-2.0
"""A manual distribution includes maintained code, never developer/project state."""

import hashlib
import json
import os
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

EXPORTER = Path(__file__).parents[1] / "tools/export_internal_engine.py"
SKILLS = (
    "analyze-project",
    "get-ideas",
    "get-groups",
    "add-group",
    "rmv-group",
    "add-decision",
    "rmv-decision",
    "orchestrator",
    "auto-code",
    "clean-reports",
    "create-project",
    "import-project",
    "create-steps-list",
    "create-feature",
    "guide-feature",
    "implement-feature",
    "review-feature",
    "code-updater",
    "docs-updater",
    "codemaster",
    "validate-feature",
)


def source_fixture(tmp_path):
    source = tmp_path / "source"
    package = source / "src/corinthos"
    paths = [
        "__init__.py",
        "_paths.py",
        "errors.py",
        "filesystem.py",
        "process_control.py",
        "providers.py",
        "user_state.py",
        "runtime.py",
        "runtime_gate.py",
        "workspace.py",
        "skills.py",
        "worker.py",
        "continuity.py",
        "gui_content.py",
        "repositories.py",
        "lifecycle.py",
        "projects.py",
        "project_cli.py",
        "analysis.py",
        "model_potency.py",
        "provider_settings.py",
        "provider_discovery.py",
        "provider_service.py",
        "native_provider.py",
        "testing.py",
        "resources/__init__.py",
        "engine/__init__.py",
        "engine/__main__.py",
        "engine/cli.py",
        "engine/workflow.py",
        "engine/store.py",
        "engine/api.py",
        "engine/integration.py",
        "engine/provider.py",
        "engine/execution_context.py",
        "engine/telemetry.py",
        "engine/usage.py",
        "core_tooling/__init__.py",
        "core_tooling/guidance.py",
        "core_tooling/graphify.py",
        "provider_adapters/__init__.py",
        "provider_adapters/transport.py",
        "provider_adapters/codex.py",
        "provider_adapters/claude.py",
        "provider_adapters/gemini.py",
        "provider_adapters/grok.py",
    ]
    for relative in paths:
        path = package / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "__version__ = '0.1.0'\n" if relative == "__init__.py" else "# maintained\n"
        )
    resources = package / "resources"
    assets = []
    for relative in (
        "ponytail/SKILL.md",
        "ponytail/review/SKILL.md",
        "licenses/ponytail/LICENSE",
        "licenses/graphify/LICENSE",
        "licenses/graphify/LICENSE-MIT",
        "licenses/graphify/NOTICE",
    ):
        data = ("upstream bytes: " + relative + "\r\n").encode()
        path = resources / "core_tooling" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        assets.append({"path": relative, "sha256": hashlib.sha256(data).hexdigest()})
    manifest = {
        "schema_version": 1,
        "ponytail": {"version": "5.3.3"},
        "graphify": {"version": "0.9.102"},
        "assets": assets,
    }
    (resources / "core_tooling/manifest.json").write_text(json.dumps(manifest))
    (resources / "workflows").mkdir()
    (resources / "workflows/cor3.json").write_text('{"schema_version":1}')
    for name in SKILLS:
        path = resources / f"blueprint/.agents/skills/{name}/SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text("# " + name + "\n")
    for name in ("AGENTS.md", "CLAUDE.md"):
        (resources / "blueprint" / name).write_text("High:\nMedium:\nLow:\n")
    (source / "docs").mkdir()
    (source / "docs/internal-engine.md").write_text("# Manual internal engine\n")
    (source / "docs/managed-projects.md").write_text("# Managed projects\n")
    (source / "docs/providers.md").write_text("# Native provider connections\n")
    (source / "docs/third-party.md").write_text("# Required notices\nSee [license](../LICENSE).\n")
    (source / "LICENSE").write_text("MPL-2.0\n")
    for relative in (
        ".git/config",
        ".venv/credential",
        "apps/desktop/private",
        "context/PROJECT.md",
        "context_agents/corinthos/engine/application.sqlite3",
        "providers.json",
        "src/corinthos/gui.py",
        "src/corinthos/engine/__pycache__/private.py",
        "src/corinthos/resources/core_tooling/secrets.json",
    ):
        path = source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("private-token-that-must-not-travel")
    return source


def test_export_is_curated_and_preserves_guidance_and_notices(tmp_path):
    source = source_fixture(tmp_path)
    target = tmp_path / "internal engine"
    export = runpy.run_path(str(EXPORTER))["export_engine"]
    result = export(source, target)
    assert result["destination"] == str(target)
    assert not (target / ".git").exists()
    assert not (target / "apps").exists()
    assert not (target / "src/corinthos/gui.py").exists()
    assert not (target / "context_agents").exists()
    assert not (target / "src/corinthos/engine/__pycache__").exists()
    for name in SKILLS:
        assert (target / f".agents/skills/{name}/SKILL.md").is_file()
    assert not (target / ".agents/skills/market-analysis").exists()
    for name in ("projects.py", "project_cli.py", "analysis.py", "model_potency.py", "testing.py"):
        assert (target / "src/corinthos" / name).is_file()
    assert (target / "src/corinthos/engine/integration.py").is_file()
    assert (target / "managed-projects.md").is_file()
    for path in target.rglob("*"):
        if path.is_file():
            assert b"private-token-that-must-not-travel" not in path.read_bytes()
    copied = target / "src/corinthos/resources/core_tooling/ponytail/SKILL.md"
    assert copied.read_bytes() == (source / copied.relative_to(target)).read_bytes()
    inventory = json.loads((target / "EXPORT-MANIFEST.json").read_text())
    for item in inventory["files"]:
        assert hashlib.sha256((target / item["path"]).read_bytes()).hexdigest() == item["sha256"]
    assert "corinthos.engine.cli:standalone" in (target / "pyproject.toml").read_text()
    assert "[license](LICENSE)" in (target / "THIRD-PARTY.md").read_text()
    assert (target / "src/corinthos/resources/core_tooling/licenses/graphify/NOTICE").is_file()


def test_existing_target_is_preserved_and_invalid_source_creates_nothing(tmp_path):
    source = source_fixture(tmp_path)
    export = runpy.run_path(str(EXPORTER))["export_engine"]
    target = tmp_path / "personal"
    target.mkdir()
    personal = target / "keep.txt"
    personal.write_text("existing work")
    with pytest.raises(FileExistsError):
        export(source, target)
    assert personal.read_text() == "existing work"
    assert list(target.iterdir()) == [personal]
    (source / "src/corinthos/engine/workflow.py").unlink()
    missing_target = tmp_path / "missing"
    with pytest.raises(ValueError, match="workflow.py"):
        export(source, missing_target)
    assert not missing_target.exists()


def test_changed_vendor_bytes_are_not_distributed(tmp_path):
    source = source_fixture(tmp_path)
    export = runpy.run_path(str(EXPORTER))["export_engine"]
    asset = source / "src/corinthos/resources/core_tooling/ponytail/SKILL.md"
    asset.write_text("changed without updating provenance")
    target = tmp_path / "engine"
    with pytest.raises(ValueError, match="digest"):
        export(source, target)
    assert not target.exists()


def test_sibling_destination_with_parent_components_is_allowed(tmp_path):
    source = source_fixture(tmp_path)
    export = runpy.run_path(str(EXPORTER))["export_engine"]
    target = source / ".." / "internal engine"
    result = export(source, target)
    assert result["destination"] == str((tmp_path / "internal engine").resolve())
    assert (tmp_path / "internal engine/EXPORT-MANIFEST.json").is_file()


def test_parent_components_cannot_hide_destination_inside_source(tmp_path):
    source = source_fixture(tmp_path)
    export = runpy.run_path(str(EXPORTER))["export_engine"]
    target = tmp_path / "outside" / ".." / "source" / "copy"
    with pytest.raises(ValueError, match="outside"):
        export(source, target)
    assert not (source / "copy").exists()


def test_missing_shared_api_is_rejected_before_creating_distribution(tmp_path):
    source = source_fixture(tmp_path)
    (source / "src/corinthos/engine/api.py").unlink()
    target = tmp_path / "internal engine"
    export = runpy.run_path(str(EXPORTER))["export_engine"]
    with pytest.raises(ValueError, match="api.py"):
        export(source, target)
    assert not target.exists()


@pytest.fixture
def external_export_directory():
    # CI's pytest base directory is deliberately inside the source checkout.
    with tempfile.TemporaryDirectory(prefix="corinthos-export-test-") as temporary:
        yield Path(temporary)


def test_exported_provider_settings_and_gate_work_without_gui_modules(
    tmp_path, external_export_directory
):
    target = external_export_directory / "manual"
    export = runpy.run_path(str(EXPORTER))["export_engine"]
    export(EXPORTER.parents[1], target)
    code = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
sys.modules['corinthos.gui'] = None
sys.modules['corinthos.application'] = None
from corinthos import provider_settings, provider_service, native_provider
from corinthos.errors import IntegrityError
assert Path(provider_settings.__file__).is_relative_to(Path(sys.argv[1]))
assert Path(native_provider.__file__).is_relative_to(Path(sys.argv[1]))
for provider in provider_settings.PROVIDERS:
    assert Path(provider_service._adapter(provider).__file__).is_relative_to(Path(sys.argv[1]))
assert provider_settings.ProviderSettings().read()['preferred_provider'] is None
try:
    provider_service.require_access()
except IntegrityError:
    pass
else:
    raise AssertionError('Standalone provider gate admitted an unverified account')
print('Standalone SQLite routing and account gate verified without GUI modules')
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", code, str(target / "src")],
        env={**os.environ, "CORINTHOS_HOME": str(tmp_path / "state")},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
