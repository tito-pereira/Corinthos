# SPDX-License-Identifier: MPL-2.0
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")


@pytest.mark.skipif(os.name != "nt" or not POWERSHELL, reason="Windows distribution staging")
def test_invalid_github_cli_cache_preserves_candidate(tmp_path):
    cache, work, candidate = (tmp_path / name for name in ("cache", "work", "candidate"))
    for path in (cache, work, candidate):
        path.mkdir()
    sentinel = candidate / "existing.txt"
    sentinel.write_text("retained")
    (cache / "gh_2.106.0_windows_amd64.zip").write_bytes(b"not the pinned archive")
    script = tmp_path / "probe.ps1"
    script.write_text(
        "param($Source, $Candidate, $Cache, $Work)\n"
        "$ErrorActionPreference='Stop'\n"
        ". (Join-Path $Source 'platform/windows/common.ps1')\n"
        ". (Join-Path $Source 'platform/windows/distribution.ps1')\n"
        "try { Add-CorinthosGitHubCLI $Source $Candidate ([pscustomobject]@{Cache=$Cache}) $Work; exit 9 }\n"
        "catch { Write-Output $_.Exception.Message; exit 7 }\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-File", str(script), str(ROOT),
         str(candidate), str(cache), str(work)],
        capture_output=True, text=True, timeout=30,
        env={key: value for key, value in os.environ.items() if key.upper() != "PSMODULEPATH"},
    )
    assert result.returncode == 7, result.stdout + result.stderr
    assert "Cached artifact size verification failed" in result.stdout
    assert sentinel.read_text() == "retained"
    assert not (candidate / "toolchains/github/bin/gh.exe").exists()
