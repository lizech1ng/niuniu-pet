#Requires -Version 5.1
<#
.SYNOPSIS
    Build GogaPet into a portable folder (and optional zip) with PyInstaller.

.DESCRIPTION
    Produces  dist\GogaPet\GogaPet.exe  plus  dist\GogaPet-Windows-Portable.zip.

    The script verifies the produced bundle before finishing: assets, Qt platform
    plugin and VC++ runtime must all be present, and the packaged exe has to pass
    `--check` and `--selftest`. A build that cannot actually start is a build
    failure here, instead of a "missing environment" report from a user later.

.PARAMETER Version
    Informational version stamp (also used by CI / the installer).

.PARAMETER Python
    Python launcher to use. Defaults to "python" (works inside an activated venv).

.PARAMETER SkipZip
    Do not create the portable zip.

.PARAMETER SkipSmokeTest
    Skip launching the packaged exe (use on machines without an interactive desktop).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Version 1.0.0
#>
[CmdletBinding()]
param(
    [string]$Version = "",
    [string]$Python = "python",
    [switch]$SkipZip,
    [switch]$SkipSmokeTest
)

$ErrorActionPreference = "Stop"

# Python 自检输出是 UTF-8；PS 5.1 默认按 cp936 解码，会把中文日志变成乱码。
try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $env:PYTHONIOENCODING = "utf-8"
    $env:PYTHONUTF8 = "1"
}
catch { }

$AppName = "GogaPet"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Entry = Join-Path $RepoRoot "main.py"
$AssetsDir = Join-Path $RepoRoot "assets"
$IconPath = Join-Path $AssetsDir "app_icon.ico"
$BuildDir = Join-Path $RepoRoot "_build"
$DistRoot = Join-Path $RepoRoot "dist"
$AppOutDir = Join-Path $DistRoot $AppName
$ExePath = Join-Path $AppOutDir "$AppName.exe"
$ZipPath = Join-Path $DistRoot "GogaPet-Windows-Portable.zip"

function Write-Step([string]$Message) {
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Fail([string]$Message) {
    throw $Message
}

# ---------------------------------------------------------------- preflight ---
if (-not (Test-Path $Entry)) { Fail "main.py not found at $Entry (run this from a full clone)." }
if (-not (Test-Path $AssetsDir)) { Fail "assets/ not found at $AssetsDir (run this from a full clone)." }
if (-not (Test-Path $IconPath)) { Fail "icon not found at $IconPath" }

$versionMatch = Select-String -Path $Entry -Pattern '^APP_VERSION\s*=\s*"([^"]+)"' | Select-Object -First 1
$sourceVersion = if ($versionMatch) { $versionMatch.Matches[0].Groups[1].Value } else { "0.0.0" }
if (-not $Version) {
    $Version = $sourceVersion
} elseif ($Version -ne $sourceVersion) {
    Write-Warning "Build version '$Version' does not match APP_VERSION='$sourceVersion' in main.py."
    Write-Warning "The packaged app reports '$sourceVersion' from --version. Bump APP_VERSION in main.py to keep them in sync."
}

Write-Step "Building $AppName v$Version"
Write-Host "    repo   : $RepoRoot"
Write-Host "    python : $Python"

& $Python -c "import sys; print('    version:', sys.version.split()[0])"
if ($LASTEXITCODE -ne 0) { Fail "Cannot run '$Python'. Pass -Python <path-to-python.exe> or activate your venv." }

& $Python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    Fail "PyInstaller is not installed for this Python.`n    $Python -m pip install -r requirements-dev.txt"
}

& $Python -c "import PyQt6, numpy, PIL" 2>$null
if ($LASTEXITCODE -ne 0) {
    Fail "Runtime dependencies are incomplete.`n    $Python -m pip install -r requirements.txt"
}

# ------------------------------------------------------------------- build ---
# NOTE: PyInstaller 6 resolves *relative* --add-data / --icon paths against
# --specpath (_build/), not the current directory. Every path below is absolute;
# that is what previously broke the build with
#   ERROR: Unable to find '<repo>\_build\assets'.
$SkinsDir = Join-Path $AssetsDir "skins"
$OffworkPath = Join-Path $AssetsDir "offwork.webp"
$OffworkSleepPath = Join-Path $AssetsDir "offwork_sleep.webp"

$pyInstallerArgs = @(
    "-m", "PyInstaller"
    "--noconfirm"
    "--clean"
    "--onedir"
    "--windowed"
    "--noupx"
    "--name", $AppName
    "--icon", $IconPath
    "--add-data", "$SkinsDir;assets\skins"
    "--add-data", "$IconPath;assets"
    "--add-data", "$OffworkPath;assets"
    "--add-data", "$OffworkSleepPath;assets"
    "--paths", $RepoRoot
    "--distpath", $DistRoot
    "--workpath", $BuildDir
    "--specpath", $BuildDir
    "--exclude-module", "tkinter"
    "--exclude-module", "torch"
    "--exclude-module", "torchvision"
    "--exclude-module", "scipy"
    "--exclude-module", "matplotlib"
    "--exclude-module", "pandas"
    "--exclude-module", "cv2"
    "--exclude-module", "PyQt6.QtWebEngineCore"
    "--exclude-module", "PyQt6.QtWebEngineWidgets"
    "--exclude-module", "PyQt6.QtQml"
    "--exclude-module", "PyQt6.QtQuick"
    "--exclude-module", "PyQt6.Qt3DCore"
    "--exclude-module", "PyQt6.QtMultimedia"
    "--exclude-module", "PyQt6.QtDesigner"
    "--exclude-module", "PyQt6.QtTest"
    $Entry
)

Push-Location $RepoRoot
try {
    if (Test-Path $DistRoot) { Remove-Item -Recurse -Force $DistRoot }
    if (Test-Path $BuildDir) { Remove-Item -Recurse -Force $BuildDir }
    New-Item -ItemType Directory -Force -Path $DistRoot | Out-Null

    & $Python @pyInstallerArgs
    if ($LASTEXITCODE -ne 0) { Fail "PyInstaller failed with exit code $LASTEXITCODE" }
}
finally {
    Pop-Location
}

# ---------------------------------------------------------------- verify ---
Write-Step "Verifying bundle contents"

if (-not (Test-Path $ExePath)) { Fail "Expected executable not found: $ExePath" }

function Assert-BundleFile([string]$Pattern, [string]$Description) {
    $hit = Get-ChildItem -Path $AppOutDir -Recurse -Filter $Pattern -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if (-not $hit) { Fail "Bundle is incomplete: missing $Description ($Pattern)" }
    Write-Host "    ok  $($hit.FullName.Substring($AppOutDir.Length + 1))"
    return $hit.FullName
}

# Ensure MSVCP140.dll is also present at _internal\ root so clean Windows machines
# without Visual C++ Redistributable installed never prompt for missing runtime DLLs.
$internalDir = Join-Path $AppOutDir "_internal"
$rootMsvcp = Join-Path $internalDir "MSVCP140.dll"
if (-not (Test-Path $rootMsvcp)) {
    $qtMsvcp = Get-ChildItem -Path $AppOutDir -Recurse -Filter "MSVCP140.dll" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($qtMsvcp) {
        Copy-Item -LiteralPath $qtMsvcp.FullName -Destination $rootMsvcp -Force
        Write-Host "    copied MSVCP140.dll -> _internal\MSVCP140.dll"
    }
}

# Assets must be reachable from sys._MEIPASS, i.e. <app>\_internal\assets\skins\...
foreach ($skin in @("niuniu", "niuniu_berry", "niuniu_frog", "niuniu_magic", "piggy", "bear", "christmas", "christmas_sweater", "suit", "goga_king")) {
    $skinMeta = Join-Path $internalDir "assets\skins\$skin\meta.json"
    if (-not (Test-Path $skinMeta)) { Fail "Bundle is incomplete: missing skin '$skin' ($skinMeta)" }
    Write-Host "    ok  _internal\assets\skins\$skin\meta.json"
}
# Qt needs the Windows platform plugin or QApplication aborts immediately.
$null = Assert-BundleFile "qwindows.dll" "Qt platform plugin"
# PyQt6 / numpy link against the MSVC runtime.
$null = Assert-BundleFile "VCRUNTIME140.dll" "MSVC runtime"
$null = Assert-BundleFile "VCRUNTIME140_1.dll" "MSVC runtime (_1)"
$null = Assert-BundleFile "MSVCP140.dll" "MSVC C++ runtime"

$sizeMb = [math]::Round(((Get-ChildItem $AppOutDir -Recurse -File | Measure-Object Length -Sum).Sum) / 1MB, 1)
Write-Host "    bundle size: $sizeMb MB"

# ------------------------------------------------------------ smoke test ---
if (-not $SkipSmokeTest) {
    # Isolate from host Python/Qt env vars to simulate a clean Windows PC without Python installed
    $savedEnv = @{}
    foreach ($k in @("PYTHONPATH", "PYTHONHOME", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH")) {
        $savedEnv[$k] = [Environment]::GetEnvironmentVariable($k, "Process")
        [Environment]::SetEnvironmentVariable($k, $null, "Process")
    }
    try {
        Write-Step "Smoke-testing packaged exe (offline env check)"
        $check = Start-Process -FilePath $ExePath -ArgumentList "--check" -PassThru -Wait
        if ($check.ExitCode -ne 0) {
            Fail "Packaged exe failed '--check' (exit $($check.ExitCode)). See $AppOutDir\env-check.txt"
        }
        $report = Join-Path $AppOutDir "env-check.txt"
        # 必须按 UTF-8 读：exe 由 Python 写出 UTF-8，PS 5.1 默认按 cp936 解码会变乱码。
        if (Test-Path $report) {
            Get-Content -LiteralPath $report -Encoding UTF8 | Where-Object { $_ -match '^\[' } | ForEach-Object { Write-Host "    $_" }
            Remove-Item -Force $report -ErrorAction SilentlyContinue
        }
        else {
            Write-Host "    (no env-check.txt written; run --check manually in a console)" -ForegroundColor Yellow
        }

        Write-Step "Smoke-testing packaged exe (window + skin decode)"
        $self = Start-Process -FilePath $ExePath -ArgumentList "--selftest" -PassThru -Wait
        if ($self.ExitCode -ne 0) {
            Fail "Packaged exe failed '--selftest' (exit $($self.ExitCode))."
        }
        $selfReport = Join-Path $AppOutDir "self-test.txt"
        if (Test-Path $selfReport) {
            Get-Content -LiteralPath $selfReport -Encoding UTF8 | ForEach-Object { Write-Host "    $_" }
            Remove-Item -Force $selfReport -ErrorAction SilentlyContinue
        }
        # Remove transient smoke-test logs/config so the portable zip stays spotless
        Remove-Item -Recurse -Force (Join-Path $AppOutDir "logs") -ErrorAction SilentlyContinue
        Write-Host "    ok  window created and idle frames decoded"
    }
    finally {
        foreach ($k in $savedEnv.Keys) {
            [Environment]::SetEnvironmentVariable($k, $savedEnv[$k], "Process")
        }
    }
}
else {
    Write-Host "==> Skipping smoke test (-SkipSmokeTest)" -ForegroundColor Yellow
}

# ------------------------------------------------------------------- zip ---
if (-not $SkipZip) {
    Write-Step "Creating portable archive"
    if (Test-Path $ZipPath) { Remove-Item -Force $ZipPath }
    Compress-Archive -Path $AppOutDir -DestinationPath $ZipPath -CompressionLevel Optimal
    $zipMb = [math]::Round((Get-Item $ZipPath).Length / 1MB, 1)
    Write-Host "    $ZipPath ($zipMb MB)"
}

Write-Host ""
Write-Host "==> Build completed successfully: $ExePath" -ForegroundColor Green
