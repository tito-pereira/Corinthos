# SPDX-License-Identifier: MPL-2.0
# Helpers for the disposable Windows installer verification.

function Initialize-SmokeProviderFixture([string] $Install, [string] $DeniedProject) {
    $fixture = @'
import contextlib, io, sys
from pathlib import Path
from corinthos.cli import main
from corinthos.errors import IntegrityError
from corinthos.provider_discovery import discover
from corinthos.provider_service import require_access, require_dispatch
from corinthos.provider_settings import ProviderSettings
from corinthos.user_state import state_root

settings = ProviderSettings()
assert settings.catalog.home == state_root(), 'Provider fixture escaped isolated user state.'
value = settings.read()
assert value['selected_provider'] is None and value['preferred_provider'] is None
denied = Path(sys.argv[1])
assert not denied.exists()
errors = io.StringIO()
with contextlib.redirect_stderr(errors):
    assert main(['project', 'init', '--root', str(denied)]) == 1
assert 'Provider verification required' in errors.getvalue()
assert not denied.exists(), 'Signed-out initialization created project state.'

# Project-only smoke tests must never dispatch this pretend provider executable.
native = discover('codex', sys.executable)
generation = settings.select('codex', native['entrypoint'], native['identity'])['generation']
assert settings.observe('codex', generation, {
    'authenticated': True,
    'eligible': True,
    'plan': 'smoke-test-paid',
    'account_id': 'smoke-test-account',
    'models': [],
    'ordinary_usage_allowed': False,
    'usage': [],
})
assert require_access()['project_access']
try:
    require_dispatch()
except IntegrityError as error:
    assert 'allowance' in str(error)
else:
    raise AssertionError('The project-only fixture allowed provider dispatch.')
'@
    Invoke-PrivatePython $Install @('-c', $fixture, $DeniedProject)
}

function Find-ProductProcesses([string[]] $Executables) {
    $names = @($Executables | ForEach-Object { [IO.Path]::GetFileName($_) } | Sort-Object -Unique)
    $where = ($names | ForEach-Object { "Name = '$_'" }) -join ' OR '
    Get-CimInstance Win32_Process -Filter $where | Where-Object { $_.ExecutablePath -in $Executables }
}

function Invoke-InstalledDesktopSmoke([string] $Desktop, [string] $PrivatePython, [string] $Project) {
    # Exercise the shipping native health boundary; the interactive GUI journey is separate.
    Assert-PlainPath $Desktop
    Assert-PlainPath $PrivatePython
    $marker = Join-Path $Project 'context_agents\corinthos\state.json'
    $before = (Get-FileHash -LiteralPath $marker -Algorithm SHA256).Hash
    $watch = [Diagnostics.Stopwatch]::StartNew()
    $process = Start-Process -FilePath $Desktop -ArgumentList '--installation-check' -PassThru -WindowStyle Hidden
    try {
        if (!$process.WaitForExit(30000)) {
            $process.Kill()
            [void] $process.WaitForExit(5000)
            throw 'The shipping desktop did not complete its adjacent private-runtime handshake.'
        }
        Assert-Smoke ($process.ExitCode -eq 0) 'The shipping desktop failed its private-runtime health handshake.'
    } finally { $process.Dispose() }
    $watch.Stop()
    Assert-Smoke (!(Find-ProductProcesses @($Desktop, $PrivatePython))) 'The health check left an owned desktop or sidecar process running.'
    Assert-Smoke ((Get-FileHash -LiteralPath $marker -Algorithm SHA256).Hash -eq $before) 'Desktop health changed project identity.'
    Write-Host 'Shipping desktop verified its adjacent Python peer and reaped it; visual GUI acceptance is recorded separately.'
    return $watch.ElapsedMilliseconds
}
