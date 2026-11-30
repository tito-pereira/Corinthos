# SPDX-License-Identifier: MPL-2.0
"""Exercise path/scope policy without installing or modifying registry state."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from corinthos import runtime_gate, updater

ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")


@pytest.mark.skipif(os.name != "nt" or not POWERSHELL, reason="Windows scope policy")
def test_scope_paths_keep_engine_and_project_data_separate(tmp_path):
    env = {
        **os.environ,
        "LOCALAPPDATA": str(tmp_path / "user"),
        "CORINTHOS_TEST_PROGRAMS": str(tmp_path / "programs"),
    }
    script = "$env:ProgramFiles = $env:CORINTHOS_TEST_PROGRAMS; . ./platform/windows/common.ps1; @((Get-CorinthosPaths -Scope User), (Get-CorinthosPaths -Scope Machine)) | ConvertTo-Json -Compress"
    value = subprocess.check_output(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", script],
        cwd=ROOT,
        env=env,
        text=True,
    )
    user, machine = json.loads(value)
    assert Path(user["Install"]) == tmp_path / "user/Programs/Corinthos/engine"
    assert Path(machine["Install"]) == tmp_path / "programs/Corinthos/engine"
    assert user["State"] == machine["State"] == str(tmp_path / "user/Corinthos")
    assert Path(user["Bin"]) == Path(user["Install"]) / "bin"
    assert Path(machine["RuntimeLock"]) == tmp_path / "programs/Corinthos/.Corinthos-runtime.lock"


@pytest.mark.skipif(os.name != "nt", reason="Windows installation detection")
@pytest.mark.parametrize("scope", ["User", "Machine"])
def test_installed_runtime_detects_selected_engine_root(tmp_path, monkeypatch, scope):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "user"))
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "programs"))
    home = tmp_path / ("user/Programs" if scope == "User" else "programs") / "Corinthos"
    engine = home / "engine"
    (engine / "runtime").mkdir(parents=True)
    monkeypatch.setattr(runtime_gate.sys, "executable", str(engine / "runtime/python.exe"))
    assert runtime_gate.installation_root() == engine


@pytest.mark.skipif(os.name != "nt" or not POWERSHELL, reason="PowerShell policy")
def test_machine_install_requires_admin_before_mutation():
    script = ". ./platform/windows/common.ps1; function Test-CorinthosAdministrator { $false }; try { Assert-CorinthosScope Machine; exit 9 } catch { $_.Exception.Message; exit 0 }"
    value = subprocess.check_output(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", script],
        cwd=ROOT,
        text=True,
    )
    assert "administrator" in value.lower()


@pytest.mark.skipif(not POWERSHELL, reason="PowerShell parser")
def test_installation_scripts_parse_without_running():
    script = "$errors = $null; $tokens = $null; foreach ($file in @('install.ps1','uninstall.ps1','platform/windows/common.ps1','platform/windows/update.ps1','platform/windows/distribution.ps1')) { [void][Management.Automation.Language.Parser]::ParseFile((Join-Path $PWD $file), [ref]$tokens, [ref]$errors); if ($errors) { $errors | Out-String | Write-Output; exit 1 } }"
    subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", script], cwd=ROOT, check=True
    )


def test_source_install_pins_complete_core_dependencies():
    manifest = json.loads((ROOT / "platform/windows/artifacts.json").read_text())
    names = {wheel["filename"].split("-")[0].replace("_", "-") for wheel in manifest["wheels"]}
    assert {
        "langgraph",
        "langgraph-checkpoint-sqlite",
        "graphifyy",
        "numpy",
        "pydantic-core",
    } <= names
    assert all(
        wheel["url"].startswith("https://files.pythonhosted.org/") for wheel in manifest["wheels"]
    )


def test_machine_update_finish_retains_ready_candidate_without_admin(tmp_path, monkeypatch):
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "programs"))
    engine = tmp_path / "programs/Corinthos/engine"
    monkeypatch.setattr(updater, "_installed", lambda: engine)
    monkeypatch.setattr(updater, "installation_root", lambda: engine)
    monkeypatch.setattr(updater, "_spawn", lambda *args, **kwargs: None)
    monkeypatch.setattr(updater, "administrator", lambda: False)
    monkeypatch.setattr("corinthos.runtime.has_active", lambda: False)
    identity = updater.update_check()["operation_id"]
    updater._change(
        identity, lambda record: record.update(phase="READY", candidate_version="0.1.1")
    )
    value = updater.update_finish(identity)
    assert value["phase"] == "READY"
    assert value["error"]["code"] == "ACCESS_DENIED"
    assert updater._record(identity)["phase"] == "READY"
    assert updater._record(identity)["candidate_version"] == "0.1.1"
