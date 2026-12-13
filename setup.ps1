#Requires -Version 5.1
<#
.SYNOPSIS
    GogaPet 一键安装脚本：挑选 Python、创建 .venv、安装依赖、跑环境自检。

.DESCRIPTION
    面向“下载了源码但不想折腾环境”的用户。脚本会：
      1. 找一个 >= 3.10 的 64 位 Python（优先 3.12 / 3.13）
      2. 在项目目录创建 .venv 虚拟环境（不影响系统 Python）
      3. 安装 requirements.txt（失败时自动换清华镜像重试一次）
      4. 执行 python main.py --check 验证环境

.PARAMETER Run
    安装完成后直接启动桌宠。

.PARAMETER Recreate
    删除已有 .venv 并重新创建（环境被装坏时用）。

.PARAMETER IndexUrl
    自定义 pip 源，例如 https://pypi.tuna.tsinghua.edu.cn/simple

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File setup.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File setup.ps1 -Run
#>
[CmdletBinding()]
param(
    [switch]$Run,
    [switch]$Recreate,
    [string]$IndexUrl = ""
)

$ErrorActionPreference = "Stop"

# 让本窗口能正确显示 Python 输出的中文（默认 cp936 会把 UTF-8 解成乱码）
try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $env:PYTHONIOENCODING = "utf-8"
}
catch { }

$RepoRoot = $PSScriptRoot
$VenvDir = Join-Path $RepoRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$Requirements = Join-Path $RepoRoot "requirements.txt"
$MirrorUrl = "https://pypi.tuna.tsinghua.edu.cn/simple"

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Write-Note([string]$Message) {
    Write-Host "    $Message" -ForegroundColor DarkGray
}

function Stop-WithHint([string]$Message, [string]$Hint) {
    Write-Host ""
    Write-Host "!!  $Message" -ForegroundColor Red
    if ($Hint) { Write-Host $Hint -ForegroundColor Yellow }
    exit 1
}

# --------------------------------------------------------------- preflight ---
if (-not (Test-Path $Requirements)) {
    Stop-WithHint "找不到 requirements.txt：$Requirements" "请在项目根目录运行本脚本。"
}

Write-Host "GogaPet 一键安装" -ForegroundColor Green
Write-Note "项目目录: $RepoRoot"

# ------------------------------------------------------------ find python ---
# 注意：不要靠解析 `python -c` 的 stdout 来探测。
# Windows PowerShell 5.1 里捕获原生命令输出、以及 py.exe 失败时往 stderr 写东西，
# 行为都不一致（PS5.1 会把 NativeCommandError 变成终止错误，PS7 不会）。
# 这里让 Python 把结果写成 JSON 文件，脚本只读文件，最稳。
function Test-PythonLauncher([string]$Exe, [string[]]$PrefixArgs) {
    $probe = Join-Path ([System.IO.Path]::GetTempPath()) ("goga-probe-" + [guid]::NewGuid().ToString("N") + ".json")
    $code = "import sys,platform,json;d={'v':'%d.%d'%(sys.version_info[0],sys.version_info[1]),'m':platform.machine() or '','b':int(sys.maxsize>2**32)};open(r'$probe','w').write(json.dumps(d))"
    $data = $null
    try {
        $null = & $Exe @PrefixArgs -c $code 2>$null
        if ($LASTEXITCODE -eq 0 -and (Test-Path -LiteralPath $probe)) {
            $data = Get-Content -LiteralPath $probe -Raw -Encoding UTF8 | ConvertFrom-Json
        }
    }
    catch {
        $data = $null
    }
    finally {
        Remove-Item -LiteralPath $probe -Force -ErrorAction SilentlyContinue
    }
    if (-not $data) { return $null }

    $ver = [string]$data.v
    if ($ver -notmatch '^\d+\.\d+$') { return $null }
    $bits = $ver.Split('.')
    if ([int]$bits[0] -lt 3) { return $null }
    if ([int]$bits[0] -eq 3 -and [int]$bits[1] -lt 10) { return $null }

    return [pscustomobject]@{
        Exe        = $Exe
        PrefixArgs = $PrefixArgs
        Version    = $ver
        Machine    = [string]$data.m
        Is64Bit    = ([int]$data.b -eq 1)
    }
}

Write-Step "查找 Python (>= 3.10, 64 位)"

$candidates = @(
    @{ Exe = "py"; Args = @("-3.12") },
    @{ Exe = "py"; Args = @("-3.13") },
    @{ Exe = "py"; Args = @("-3.11") },
    @{ Exe = "py"; Args = @("-3.10") },
    @{ Exe = "py"; Args = @("-3") },
    @{ Exe = "python"; Args = @() }
)

$BasePython = $null
$found32 = @()
foreach ($candidate in $candidates) {
    $probe = Test-PythonLauncher -Exe $candidate.Exe -PrefixArgs $candidate.Args
    if (-not $probe) { continue }
    if (-not $probe.Is64Bit -or $probe.Machine -notmatch "64|ARM64|AMD64") {
        Write-Note "跳过 Python $($probe.Version)（32 位，PyQt6 没有对应的 wheel）"
        $found32 += $probe.Version
        continue
    }
    $BasePython = $probe
    break
}

if (-not $BasePython) {
    $hint = if ($found32.Count -gt 0) {
        @"
检测到 32 位 Python $($found32 -join ', ')，但 PyQt6 / numpy 只提供 64 位 wheel。
请安装 64 位 Python 3.12：
    https://www.python.org/downloads/windows/
务必选择 "Windows installer (64-bit)" 并勾选 "Add python.exe to PATH"，
然后重新运行本脚本。
"@
    }
    else {
        @"
请先安装 Python（推荐 3.12 64 位）：
    https://www.python.org/downloads/windows/
安装时务必勾选 "Add python.exe to PATH"，然后重新运行本脚本。
"@
    }
    Stop-WithHint "没有找到可用的 Python 3.10+ (64 位)。" $hint
}

Write-Note "使用 Python $($BasePython.Version) ($($BasePython.Machine))"
if ($BasePython.Version -notmatch "^3\.(12|13)$") {
    Write-Note "提示：推荐 3.12，wheel 最全。当前版本一般也能用。"
}

# ------------------------------------------------------------------- venv ---
Write-Step "准备虚拟环境 .venv"

if ($Recreate -and (Test-Path $VenvDir)) {
    Write-Note "删除已有 .venv"
    Remove-Item -Recurse -Force $VenvDir
}

if (-not (Test-Path $VenvPython)) {
    $venvArgs = @($BasePython.PrefixArgs) + @("-m", "venv", $VenvDir)
    & $BasePython.Exe @venvArgs
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPython)) {
        Stop-WithHint "创建虚拟环境失败。" "可尝试：$($BasePython.Exe) $($BasePython.PrefixArgs -join ' ') -m venv .venv"
    }
    Write-Note "已创建 $VenvDir"
}
else {
    Write-Note "复用已有 $VenvDir（如需重装请加 -Recreate）"
}

# -------------------------------------------------------------------- pip ---
Write-Step "安装依赖（约 60 MB，首次可能需要几分钟）"

& $VenvPython -m pip install --upgrade pip setuptools wheel --quiet
if ($LASTEXITCODE -ne 0) { Write-Note "pip 自身升级失败，继续尝试安装依赖" }

function Install-Requirements([string]$ExtraIndexArg) {
    # --timeout / --retries：默认源在国内偶尔会「连上了但极慢」，
    # 让它尽快失败，好让脚本换镜像重试，而不是卡在那里不动。
    $pipArgs = @(
        "-m", "pip", "install", "-r", $Requirements,
        "--disable-pip-version-check",
        "--timeout", "20", "--retries", "2"
    )
    if ($ExtraIndexArg) { $pipArgs += @("-i", $ExtraIndexArg) }
    # 关键：pip 的输出必须直接写到控制台（*>&1 + Write-Host）。
    # 若让函数把 pip 的 stdout 一起 return，调用方拿到的是「输出数组 + 退出码」，
    # 之后 `$exit -ne 0` 会对整个数组做过滤，结果永远为真 —— 明明装好了却报安装失败。
    & $VenvPython @pipArgs *>&1 | ForEach-Object { Write-Host $_ }
    return [int]$LASTEXITCODE
}

# 国内用户默认先走清华镜像（快且稳定），失败再回落到官方 PyPI。
# 想强制用官方源：-IndexUrl https://pypi.org/simple
$sources = if ($IndexUrl) { @($IndexUrl) } else { @($MirrorUrl, "") }

$exit = 1
foreach ($source in $sources) {
    $label = if ($source) { $source } else { "https://pypi.org/simple （官方源）" }
    Write-Note "pip 源: $label"
    $exit = Install-Requirements $source
    if ($exit -eq 0) { break }
    if ($source) { Write-Note "该源安装失败，换下一个源重试…" }
}

if ($exit -ne 0) {
    $hint = @"
常见原因与处理：
  1. 网络问题：换一个源重试，例如
       powershell -ExecutionPolicy Bypass -File setup.ps1 -IndexUrl https://pypi.org/simple
  2. 公司代理：设置环境变量 HTTPS_PROXY 后重试
  3. 杀毒软件拦截：临时关闭后重试
  4. Python 版本太新（如 3.14）：装 3.12 后再运行本脚本 -Recreate
"@
    Stop-WithHint "依赖安装失败。" $hint
}

# ------------------------------------------------------------------ check ---
Write-Step "环境自检"

$env:PYTHONIOENCODING = "utf-8"
& $VenvPython (Join-Path $RepoRoot "main.py") --check
$checkExit = $LASTEXITCODE

Write-Host ""
if ($checkExit -ne 0) {
    Stop-WithHint "环境自检未通过（见上）。" "按提示补齐后重新运行：powershell -ExecutionPolicy Bypass -File setup.ps1"
}

Write-Host "环境就绪！" -ForegroundColor Green
Write-Host ""
Write-Host "启动方式：" -ForegroundColor Cyan
Write-Host "  1) 双击 launch_videopet.vbs（无控制台窗口）"
Write-Host "  2) .venv\Scripts\pythonw.exe main.py"
Write-Host "  3) 再次运行自检：.venv\Scripts\python.exe main.py --check"
Write-Host ""

if ($Run) {
    Write-Step "启动 GogaPet"
    Start-Process -FilePath (Join-Path $VenvDir "Scripts\pythonw.exe") -ArgumentList (Join-Path $RepoRoot "main.py") -WorkingDirectory $RepoRoot
}
