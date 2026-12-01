# SPDX-License-Identifier: MPL-2.0
import os
import sys
from pathlib import Path

import pytest

from corinthos.provider_discovery import discover


@pytest.mark.skipif(os.name != "nt", reason="Windows npm vendor executable and command shim layout")
def test_native_codex_is_found_below_npm_shim_without_running_shell(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.chdir(project)
    prefix = tmp_path / "npm with spaces"
    target = (
        prefix
        / "node_modules/@openai/codex/node_modules/@openai/codex-win32-x64/vendor/x86_64-pc-windows-msvc/bin/codex.exe"
    )
    target.parent.mkdir(parents=True)
    target.write_bytes(b"MZ native fixture")
    package = prefix / "node_modules/@openai/codex"
    (package / "bin").mkdir()
    (package / "bin/codex.js").write_text("// npm launcher fixture")
    (package / "package.json").write_text('{"bin":{"codex":"bin/codex.js"}}')
    (prefix / "node.exe").write_bytes(b"MZ node fixture")
    (prefix / "codex.cmd").write_text("must never run")
    monkeypatch.setenv("PATH", str(prefix))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    result = discover("codex")
    assert result["command"] == [str(target)]
    assert result["installed"]


def test_gemini_javascript_entrypoint_runs_directly_through_native_node(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.chdir(project)
    prefix = tmp_path / "npm"
    cli = prefix / "node_modules/@google/gemini-cli/dist/index.js"
    cli.parent.mkdir(parents=True)
    cli.write_text("// public CLI fixture")
    node = prefix / ("node.exe" if os.name == "nt" else "node")
    node.write_bytes(b"MZ node fixture")
    node.chmod(0o700)
    monkeypatch.setenv("PATH", str(prefix))
    result = discover("gemini")
    assert result["entrypoint"] == str(cli)
    assert result["command"] == [str(node), str(cli)]


def test_project_executable_is_not_selected_implicitly(tmp_path, monkeypatch):
    executable = tmp_path / ("grok.exe" if os.name == "nt" else "grok")
    executable.write_bytes(b"MZ project fixture")
    executable.chmod(0o700)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "absent-home")
    assert not discover("grok")["installed"]


def test_explicit_native_path_is_validated_and_identity_changes(tmp_path):
    result = discover("codex", sys.executable)
    assert result["installed"]
    assert result["command"] == [str(Path(sys.executable).resolve(strict=True))]
    assert result["identity"]
    with pytest.raises(ValueError):
        discover("unsupported", sys.executable)
    script = tmp_path / "wrapper.cmd"
    script.write_text("not a native entrypoint")
    with pytest.raises(ValueError, match="native"):
        discover("codex", str(script))


@pytest.mark.parametrize("entrypoint_kind", ["native", "javascript", "node"])
def test_discovery_identity_changes_when_a_command_file_is_replaced(
    tmp_path, monkeypatch, entrypoint_kind
):
    import subprocess

    prefix = tmp_path / "tools"
    prefix.mkdir()
    node = prefix / ("node.exe" if os.name == "nt" else "node")
    node.write_bytes(b"native runtime fixture")
    node.chmod(0o700)
    native = prefix / ("codex.exe" if os.name == "nt" else "codex")
    native.write_bytes(b"native provider fixture")
    native.chmod(0o700)
    script = prefix / "gemini.js"
    script.write_text("throw new Error('discovery must never execute this fixture');")
    monkeypatch.setenv("PATH", str(prefix))

    def forbid_execution(*args, **kwargs):
        pytest.fail("Discovery must inspect files without launching them.")

    monkeypatch.setattr(subprocess, "Popen", forbid_execution)
    provider, entrypoint = ("codex", native) if entrypoint_kind == "native" else ("gemini", script)
    first = discover(provider, str(entrypoint))
    target = node if entrypoint_kind == "node" else entrypoint
    original = target.stat()
    replacement = prefix / "replacement"
    replacement.write_bytes(target.read_bytes() + b"\nreplacement changes the stat identity")
    replacement.chmod(0o700)
    replacement.replace(target)

    second = discover(provider, str(entrypoint))
    assert target.stat().st_size != original.st_size
    assert first["installed"] and second["installed"]
    assert first["command"] == second["command"]
    assert first["identity"] != second["identity"]
