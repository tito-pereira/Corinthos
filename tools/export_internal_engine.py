# SPDX-License-Identifier: MPL-2.0
"""Export the maintained internal engine without a repository or project state."""

import argparse
import ast
import hashlib
import json
import stat
from pathlib import Path, PurePosixPath

_BASE_MODULES = (
    "__init__.py",
    "_paths.py",
    "errors.py",
    "filesystem.py",
    "process_control.py",
    "runtime.py",
    "runtime_gate.py",
    "workspace.py",
    "skills.py",
    "worker.py",
    "continuity.py",
    "gui_content.py",
    "repositories.py",
    "lifecycle.py",
    "providers.py",
    "user_state.py",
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
)
_ENGINE_MODULES = (
    "__init__.py",
    "__main__.py",
    "cli.py",
    "workflow.py",
    "store.py",
    "provider.py",
    "execution_context.py",
    "telemetry.py",
    "usage.py",
    "api.py",
    "integration.py",
)
_SKILLS = (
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
_REQUIRED_ASSETS = {
    "ponytail/SKILL.md",
    "ponytail/review/SKILL.md",
    "licenses/ponytail/LICENSE",
    "licenses/graphify/LICENSE",
    "licenses/graphify/LICENSE-MIT",
    "licenses/graphify/NOTICE",
}


def _plain(path, *, file=False):
    path = Path(path).absolute()
    for current in (*reversed(path.parents), path):
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        expected = stat.S_ISREG if file and current == path else stat.S_ISDIR
        if (
            stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & 0x400
            or not expected(info.st_mode)
            or (file and current == path and info.st_nlink != 1)
        ):
            raise ValueError("Use ordinary local source and destination paths without links.")
    return path


def _version(data):
    for node in ast.parse(data.decode("utf-8")).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__version__" for target in node.targets
        ):
            value = ast.literal_eval(node.value)
            if isinstance(value, str):
                return value
    raise ValueError("The source package has no literal version.")


def _pyproject(version):
    return f'''# SPDX-License-Identifier: MPL-2.0
[build-system]
requires = ["setuptools>=77"]
build-backend = "setuptools.build_meta"

[project]
name = "corinthos-internal-engine"
version = "{version}"
description = "Corinthos internal workflows and manual engineering skills."
readme = "README.md"
requires-python = ">=3.12"
license = "MPL-2.0"
license-files = ["LICENSE", "THIRD-PARTY.md", "src/corinthos/resources/core_tooling/licenses/*/*"]
dependencies = [
  "langgraph>=1.2.24,<2",
  "langgraph-checkpoint-sqlite>=3.1.3,<4",
  "graphifyy==0.9.102",
  "tree-sitter-sql==0.3.13",
]

[project.scripts]
corinthos = "corinthos.engine.cli:standalone"
corinthos-engine = "corinthos.engine.cli:main"

[tool.setuptools.packages.find]
where = ["src"]

[tool.setuptools.package-data]
"corinthos.resources" = ["workflows/*.json", "core_tooling/*.json", "core_tooling/ponytail/*.md", "core_tooling/ponytail/review/*.md", "core_tooling/licenses/*/*", "blueprint/.agents/skills/*/SKILL.md"]
'''.encode("utf-8")


def _inputs(source):
    payload = {}

    def read(relative, destination=None):
        path = _plain(source / relative, file=True)
        if not path.is_file():
            raise ValueError(f"Required engine source is missing: {relative}")
        data = path.read_bytes()
        payload[destination or relative] = data
        return data

    package = "src/corinthos/"
    for name in _BASE_MODULES:
        read(package + name)
    for name in _ENGINE_MODULES:
        read(package + "engine/" + name)
    for directory in ("engine", "core_tooling", "provider_adapters"):
        root = _plain(source / package / directory)
        for path in sorted(root.rglob("*.py")):
            if any(
                part in {"__pycache__", ".git", ".venv"} for part in path.relative_to(root).parts
            ):
                continue
            read(path.relative_to(source).as_posix())
    read("LICENSE")
    read("docs/internal-engine.md", "README.md")
    read("docs/managed-projects.md", "managed-projects.md")
    read("docs/providers.md", "providers.md")
    notices = read("docs/third-party.md", "THIRD-PARTY.md")
    payload["THIRD-PARTY.md"] = notices.replace(b"(../LICENSE)", b"(LICENSE)")
    resource_root = package + "resources/core_tooling/"
    manifest = json.loads(read(resource_root + "manifest.json"))
    if (
        manifest.get("schema_version") != 1
        or manifest.get("ponytail", {}).get("version") != "5.3.3"
        or manifest.get("graphify", {}).get("version") != "0.9.102"
    ):
        raise ValueError("Unsupported pinned core-tooling manifest.")
    declared = set()
    for asset in manifest["assets"]:
        relative = PurePosixPath(asset["path"])
        if relative.is_absolute() or ".." in relative.parts or "\\" in str(relative):
            raise ValueError("Invalid bundled asset path.")
        data = read(resource_root + relative.as_posix())
        if hashlib.sha256(data).hexdigest() != asset["sha256"]:
            raise ValueError("Bundled asset digest does not match its manifest.")
        declared.add(relative.as_posix())
    if not _REQUIRED_ASSETS <= declared:
        raise ValueError("The pinned guidance/license inventory is incomplete.")
    read(package + "resources/workflows/cor3.json")
    for name in _SKILLS:
        relative = f".agents/skills/{name}/SKILL.md"
        data = read(package + "resources/blueprint/" + relative)
        payload[relative] = data
    for name in ("AGENTS.md", "CLAUDE.md"):
        payload[name] = read(package + "resources/blueprint/" + name)
    payload["pyproject.toml"] = _pyproject(_version(payload[package + "__init__.py"]))
    payload["run.ps1"] = b"""# SPDX-License-Identifier: MPL-2.0
$enginePython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $enginePython)) {
    throw 'Create .venv and install this folder first; see README.md.'
}
& $enginePython -c 'from corinthos.engine.cli import standalone; raise SystemExit(standalone())' @args
exit $LASTEXITCODE
"""
    payload[".gitignore"] = b".venv/\n__pycache__/\n*.py[cod]\n*.egg-info/\nbuild/\ndist/\n"
    return payload


def export_engine(source_repo, destination):
    """Write a complete curated copy to a new or empty ordinary directory."""
    source = _plain(source_repo).resolve(strict=False)
    target = _plain(destination).resolve(strict=False)
    if not source.is_dir():
        raise ValueError("Select an existing source repository.")
    if target == source or target.is_relative_to(source) or source.is_relative_to(target):
        raise ValueError("The manual distribution must be outside its source repository.")
    if target.exists() and any(target.iterdir()):
        raise FileExistsError("The destination contains files; existing work was preserved.")
    payload = _inputs(source)
    inventory = {
        "schema_version": 1,
        "distribution": "corinthos-internal-engine",
        "files": [
            {"path": path, "sha256": hashlib.sha256(data).hexdigest()}
            for path, data in sorted(payload.items())
        ],
    }
    target.mkdir(parents=True, exist_ok=True)
    for relative, data in sorted(payload.items()):
        path = _plain(target / relative, file=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as output:
            output.write(data)
    manifest_data = (json.dumps(inventory, indent=2) + "\n").encode("utf-8")
    with (target / "EXPORT-MANIFEST.json").open("xb") as output:
        output.write(manifest_data)
    return {
        "destination": str(target),
        "files": len(payload),
        "manifest_sha256": hashlib.sha256(manifest_data).hexdigest(),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", help="New or empty folder outside the source repository.")
    args = parser.parse_args(argv)
    try:
        result = export_engine(Path(__file__).resolve().parents[1], args.destination)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, str(error) + "\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
