# SPDX-License-Identifier: MPL-2.0

function Show-InstallProgress([int] $Percent, [string] $Message) {
    $Percent = [Math]::Max($script:InstallPercent, $Percent)
    $script:InstallPercent = $Percent
    $filled = [int] [Math]::Floor($Percent / 5)
    $bar = ([string] [char] 0x2588) * $filled + ([string] [char] 0x2591) * (20 - $filled)
    Write-Progress -Activity 'Installing Corinthos' -Status $Message -PercentComplete $Percent
    Write-Host ('[{0}] {1}%  {2}' -f $bar, $Percent, $Message)
}

function Receive-Artifact($Uri, [long] $Bytes, [string] $Destination, [int] $Start, [int] $End, [string[]] $RedirectHosts = @()) {
    if (!('System.Net.Http.HttpClient' -as [type])) { Add-Type -AssemblyName System.Net.Http }
    $handler = [Net.Http.HttpClientHandler]::new()
    $handler.AllowAutoRedirect = $false
    $client = [Net.Http.HttpClient]::new($handler)
    $cancel = [Threading.CancellationTokenSource]::new([TimeSpan]::FromMinutes(3))
    try {
        $downloadUri = $Uri
        for ($redirect = 0; ; $redirect++) {
            $response = $client.GetAsync($downloadUri, [Net.Http.HttpCompletionOption]::ResponseHeadersRead, $cancel.Token).GetAwaiter().GetResult()
            if ([int] $response.StatusCode -notin @(301, 302, 303, 307, 308)) { break }
            try {
                if ($redirect -ge 3 -or !$response.Headers.Location) { throw 'Artifact redirect limit exceeded or location missing.' }
                $next = [Uri]::new($downloadUri, $response.Headers.Location)
                if ($next.Scheme -cne 'https' -or !$next.IsDefaultPort -or $next.UserInfo -or $next.Fragment -or
                    $next.Host -cnotin $RedirectHosts) {
                    throw 'Artifact redirect destination is not approved.'
                }
                $downloadUri = $next
            } finally { $response.Dispose() }
        }
        try {
            if ([int] $response.StatusCode -ne 200) {
                throw "Download returned HTTP $([int] $response.StatusCode) for $($Uri.AbsolutePath)."
            }
            $length = $response.Content.Headers.ContentLength
            if ($null -ne $length -and $length -ne $Bytes) {
                throw 'Download length differs from the pinned artifact.'
            }
            $stream = $response.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
            $output = [IO.File]::Open($Destination, [IO.FileMode]::CreateNew)
            try {
                $buffer = [byte[]]::new(65536)
                $total = 0L
                while ($count = $stream.ReadAsync($buffer, 0, $buffer.Length, $cancel.Token).GetAwaiter().GetResult()) {
                    $total += $count
                    if ($total -gt $Bytes) { throw 'Download exceeded the pinned artifact size.' }
                    $output.Write($buffer, 0, $count)
                    if ($null -ne $length) {
                        $percent = $Start + [int] [Math]::Floor(($End - $Start) * $total / $length)
                        if ($percent -gt $script:InstallPercent) {
                            Show-InstallProgress $percent "Downloading $([IO.Path]::GetFileName($Destination))"
                        }
                    }
                }
                if ($total -ne $Bytes) { throw 'Download ended before the pinned artifact size.' }
            } finally { $output.Dispose() }
        } finally { $response.Dispose() }
    } finally {
        $cancel.Dispose()
        $client.Dispose()
    }
}

function Get-PinnedArtifact($Pin, [string] $ExpectedHost, [string] $Cache, [string] $Work, [int] $Start, [int] $End, [long] $MaxBytes = 64MB, [string[]] $RedirectHosts = @()) {
    $uri = [Uri] $Pin.url
    $extensions = if ($MaxBytes -gt 64MB) { 'zip|whl|tgz|tar\.xz' } else { 'zip|whl' }
    if ($MaxBytes -gt 128MB -or $Pin.filename -cnotmatch "^[a-zA-Z0-9_.-]+\.($extensions)$" -or
        $Pin.sha256 -cnotmatch '^[0-9a-f]{64}$' -or $Pin.bytes -lt 1 -or $Pin.bytes -gt $MaxBytes -or
        $uri.Scheme -cne 'https' -or $uri.Host -cne $ExpectedHost -or
        !$uri.IsDefaultPort -or $uri.UserInfo -or $uri.Query -or $uri.Fragment -or
        [IO.Path]::GetFileName($uri.AbsolutePath) -cne $Pin.filename) {
        throw 'The distribution manifest contains an invalid artifact pin.'
    }
    $cached = Join-Path $Cache $Pin.filename
    $artifact = Join-Path $Work $Pin.filename
    Assert-PlainPath $cached
    $usingCache = [IO.File]::Exists($cached)
    if ($usingCache) {
        if ([IO.FileInfo]::new($cached).Length -ne $Pin.bytes) {
            throw "Cached artifact size verification failed. Remove $cached and retry."
        }
        [IO.File]::Copy($cached, $artifact)
    } else {
        Show-InstallProgress $Start "Downloading $($Pin.filename)"
        Receive-Artifact $uri $Pin.bytes $artifact $Start $End $RedirectHosts
    }
    Show-InstallProgress $End "Verifying $($Pin.filename)"
    $hash = (Get-FileHash -LiteralPath $artifact -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($hash -cne $Pin.sha256) {
        if ($usingCache) { throw "Cached artifact SHA-256 verification failed. Remove $cached and retry." }
        throw "SHA-256 verification failed for $($Pin.filename). Retry from a trusted checkout."
    }
    if (!$usingCache) {
        $pending = Join-Path $Cache ('.download-' + [guid]::NewGuid().ToString('N') + '.tmp')
        try {
            [IO.File]::Copy($artifact, $pending)
            [IO.File]::Move($pending, $cached)
        } finally { [IO.File]::Delete($pending) }
    }
    return $artifact
}

function Copy-ApplicationFiles([string] $Source, [string] $Destination) {
    Assert-PlainPath $Source
    [void] [IO.Directory]::CreateDirectory($Destination)
    foreach ($item in Get-ChildItem -LiteralPath $Source -Force) {
        if ($item.Name -eq '__pycache__') { continue }
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "The source checkout contains a redirected application entry: $($item.FullName)."
        }
        $target = Join-Path $Destination $item.Name
        if ($item.PSIsContainer) { Copy-ApplicationFiles $item.FullName $target }
        elseif ($item.Extension -in @('.py', '.json', '.yaml', '.md')) { [IO.File]::Copy($item.FullName, $target) }
    }
}

function Get-LauncherCompiler {
    $windows = [IO.Path]::GetDirectoryName([Environment]::SystemDirectory)
    $compiler = Join-Path $windows 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    Assert-PlainPath $compiler
    if (![IO.File]::Exists($compiler)) { throw 'The Windows .NET Framework x64 compiler is unavailable.' }
    return $compiler
}

function New-PrivateRuntimeCandidate([string] $Source, $Paths, [string] $Work, [string] $Compiler) {
    if (!('System.IO.Compression.ZipFile' -as [type])) {
        Add-Type -AssemblyName System.IO.Compression.FileSystem
    }
    if (!('System.Net.Http.HttpClient' -as [type])) { Add-Type -AssemblyName System.Net.Http }
    $manifestPath = Join-Path $Source 'platform\windows\artifacts.json'
    Assert-PlainPath $manifestPath
    $manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($manifest.schema -ne 1 -or $manifest.python.version -cne '3.14.10' -or
        $manifest.python.filename -cne 'python-3.14.10-embed-amd64.zip' -or
        $manifest.wheels.Count -lt 3 -or $manifest.wheels.Count -gt 150) {
        throw 'The distribution manifest does not describe the supported private runtime and dependencies.'
    }
    $candidate = Join-Path $Work 'candidate'
    foreach ($name in @('bin', 'runtime', 'app', 'resources', 'platform\windows')) {
        [void] [IO.Directory]::CreateDirectory((Join-Path $candidate $name))
    }
    $runtime = Get-PinnedArtifact $manifest.python 'www.python.org' $Paths.Cache $Work 12 38
    [IO.Compression.ZipFile]::ExtractToDirectory($runtime, (Join-Path $candidate 'runtime'))
    Show-InstallProgress 40 'Private Python runtime verified and staged'
    for ($index = 0; $index -lt $manifest.wheels.Count; $index++) {
        $start = 44 + [int] [Math]::Floor(24 * $index / $manifest.wheels.Count)
        $end = 44 + [int] [Math]::Floor(24 * ($index + 1) / $manifest.wheels.Count)
        $wheel = Get-PinnedArtifact $manifest.wheels[$index] 'files.pythonhosted.org' $Paths.Cache $Work $start $end
        [IO.Compression.ZipFile]::ExtractToDirectory($wheel, (Join-Path $candidate 'app'))
    }
    Show-InstallProgress 68 'Pinned dependencies staged'
    Copy-ApplicationFiles (Join-Path $Source 'src\corinthos') (Join-Path $candidate 'app\corinthos')
    [IO.File]::WriteAllLines((Join-Path $candidate 'runtime\python314._pth'), @('python314.zip', '.', '..\app'))
    $launcherSource = Join-Path $Source 'platform\windows\launcher.cs'
    $launcherIcon = Join-Path $Source 'apps\desktop\src-tauri\icons\icon.ico'
    $launcher = Join-Path $candidate 'bin\corinthos.exe'
    Assert-PlainPath $launcherSource
    Assert-PlainPath $launcherIcon
    & $Compiler /nologo /target:exe /platform:x64 "/out:$launcher" "/win32icon:$launcherIcon" $launcherSource | Out-Host
    if ($LASTEXITCODE -ne 0 -or ![IO.File]::Exists($launcher)) { throw 'Could not compile the local launcher.' }
    [IO.File]::Copy($manifestPath, (Join-Path $candidate 'resources\artifacts.json'))
    [IO.File]::Copy((Join-Path $Source 'LICENSE'), (Join-Path $candidate 'resources\LICENSE'))
    [IO.File]::Copy((Join-Path $Source 'uninstall.ps1'), (Join-Path $candidate 'uninstall.ps1'))
    foreach ($name in @('common.ps1', 'distribution.ps1', 'release.ps1', 'update.ps1')) {
        [IO.File]::Copy((Join-Path $Source "platform\windows\$name"), (Join-Path $candidate "platform\windows\$name"))
    }
    return $candidate
}

function Add-CorinthosGitHubCLI([string] $Source, [string] $Candidate, $Paths, [string] $Work) {
    $pinPath = Join-Path $Source 'platform\windows\github-cli.json'
    Assert-PlainPath $pinPath
    $pin = Get-Content -LiteralPath $pinPath -Raw | ConvertFrom-Json
    if ($pin.schema -ne 1 -or $pin.version -cnotmatch '^\d+\.\d+\.\d+$' -or
        $pin.filename -cne "gh_$($pin.version)_windows_amd64.zip" -or
        $pin.url -cne "https://github.com/cli/cli/releases/download/v$($pin.version)/$($pin.filename)") {
        throw 'Invalid pinned GitHub CLI release.'
    }
    $archivePath = Get-PinnedArtifact $pin 'github.com' $Paths.Cache $Work 72 74 -RedirectHosts @('release-assets.githubusercontent.com')
    $destination = Join-Path $Candidate 'toolchains\github'
    Assert-PlainPath $destination
    [void] [IO.Directory]::CreateDirectory((Join-Path $destination 'bin'))
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [IO.Compression.ZipFile]::OpenRead($archivePath)
    try {
        foreach ($name in @('bin/gh.exe', 'LICENSE')) {
            $entries = @($archive.Entries | Where-Object { $_.FullName -ceq $name })
            if ($entries.Count -ne 1 -or $entries[0].Length -lt 1 -or $entries[0].Length -gt 128MB) {
                throw 'The verified GitHub CLI archive has unexpected contents.'
            }
            $target = Join-Path $destination $name
            Assert-PlainPath $target
            $inputStream = $entries[0].Open()
            try {
                $outputStream = [IO.File]::Open($target, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
                try { $inputStream.CopyTo($outputStream) } finally { $outputStream.Dispose() }
            } finally { $inputStream.Dispose() }
        }
    } finally { $archive.Dispose() }
    $executable = Join-Path $destination 'bin\gh.exe'
    $version = @(& $executable --version 2>$null)
    if ($LASTEXITCODE -ne 0 -or !$version.Count -or
        $version[0] -cnotmatch ('^gh version ' + [regex]::Escape($pin.version) + '(\s|$)')) {
        throw 'The pinned GitHub CLI failed its version check.'
    }
    [IO.File]::Copy($pinPath, (Join-Path $Candidate 'resources\github-cli.json'))
}

function New-InstallCandidate([string] $Source, $Paths, [string] $Work, [string] $Compiler) {
    $desktop = New-CorinthosDesktopBuild -Source $Source -Paths $Paths -Work $Work
    $candidate = New-PrivateRuntimeCandidate $desktop.SourceSnapshot $Paths $Work $Compiler
    Add-CorinthosGitHubCLI $desktop.SourceSnapshot $candidate $Paths $Work
    Assert-PlainPath $desktop.Executable
    [IO.File]::Copy($desktop.Executable, (Join-Path $candidate 'bin\corinthos-desktop.exe'))
    [IO.File]::Copy($desktop.ManifestPath, (Join-Path $candidate 'resources\toolchain-artifacts.json'))
    Write-CorinthosReleaseRecord $desktop.SourceSnapshot $candidate $desktop.Provenance
    Show-InstallProgress 75 'Corinthos desktop and command staged'
    return $candidate
}

function Invoke-PrivatePython([string] $Install, [string[]] $Arguments) {
    $python = Join-Path $Install 'runtime\python.exe'
    Assert-PlainPath $python
    & $python -I -B -X utf8 @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Private Python check failed (exit $LASTEXITCODE): $($Arguments[0])." }
}

function Test-InstallCandidate([string] $Install) {
    $probe = @'
import json, platform, sys
from importlib.resources import files
from pathlib import Path
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
import corinthos
from corinthos.workspace import WORKSPACE_FORMAT
from corinthos.application import service
from corinthos.engine.workflow import CoreEngine
from langgraph.checkpoint.sqlite import SqliteSaver
import graphify
from graphify.extractors.sql import extract_sql
sql_probe = extract_sql(Path('schema.sql'), content=b'CREATE TABLE corinthos_sql_health (id INTEGER PRIMARY KEY);')
assert not sql_probe.get('error'), sql_probe.get('error')
assert any(node.get('label') == 'corinthos_sql_health' for node in sql_probe['nodes'])
assert platform.python_version() == '3.14.10' and sys.flags.isolated and sys.flags.no_site
runtime = Path(sys.executable).resolve().parent
app = runtime.parent / 'app'
assert all(Path(item).resolve().is_relative_to(runtime) or Path(item).resolve() == app for item in sys.path)
assert Path(corinthos.__file__).resolve().is_relative_to(app)
assert WORKSPACE_FORMAT == 1
blueprint = files('corinthos.resources').joinpath('blueprint')
skills = blueprint.joinpath('.agents', 'skills')
stages = json.loads(files('corinthos.resources').joinpath('workflows/cor3.json').read_text())['stages']
assert {entry.name for entry in skills.iterdir() if entry.joinpath('SKILL.md').is_file()} == set(stages)
assert {'project.init', 'skill.run', 'run.cancel', 'continuity.save', 'update.finish'} <= service.OPERATIONS.keys()
key = Ed25519PublicKey.from_public_bytes(bytes.fromhex('d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a'))
signature = bytes.fromhex('e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b')
key.verify(signature, b'')
try:
    key.verify(signature, b'\0')
except InvalidSignature:
    pass
else:
    raise AssertionError('The private Ed25519 verifier accepted modified bytes.')
print(corinthos.__version__)
'@
    return Invoke-PrivatePython $Install @('-c', $probe)
}

function Test-DesktopCandidate([string] $Install) {
    Test-CorinthosReleaseRecord $Install
    $desktop = Join-Path $Install 'bin\corinthos-desktop.exe'
    Assert-PlainPath $desktop
    $process = Start-Process -FilePath $desktop -ArgumentList '--installation-check' -WorkingDirectory (Split-Path -Parent $desktop) -WindowStyle Hidden -PassThru
    try {
        if (!$process.WaitForExit(30000)) {
            $process.Kill()
            [void] $process.WaitForExit(5000)
            throw 'The staged desktop did not complete the private-runtime health check.'
        }
        if ($process.ExitCode -ne 0) { throw 'The desktop could not verify its private-runtime sidecar.' }
    } finally { $process.Dispose() }
}

function Write-InstallManifest([string] $Install, [string] $State, [string] $Version, [string] $Work) {
    $path = Join-Path $Install 'installation.json'
    $temporary = Join-Path $Work 'installation-next.json'
    $entries = if ($State -eq 'staged') {
        @(Get-SetupInventory $Install -ProtectProjects) + @('file:installation.json')
    } else { (Read-InstallManifest $Install).entries }
    $value = [ordered] @{
        schema = 1
        owner = 'corinthos-core'
        state = $State
        version = $Version
        python = '3.14.10'
        scope = if ($script:CorinthosScope) { $script:CorinthosScope } else { 'User' }
        artifact_manifest_sha256 = (Get-FileHash -LiteralPath (Join-Path $Install 'resources\artifacts.json')).Hash.ToLowerInvariant()
        entries = @($entries | Sort-Object)
    }
    $json = $value | ConvertTo-Json
    if ([Text.Encoding]::UTF8.GetByteCount($json) -gt $script:MaxInstallationMarkerBytes) {
        throw 'The Corinthos installation marker is oversized. The candidate was not published.'
    }
    [IO.File]::WriteAllText($temporary, $json)
    if ([IO.File]::Exists($path)) { [IO.File]::Replace($temporary, $path, [NullString]::Value) }
    else { [IO.File]::Move($temporary, $path) }
}
