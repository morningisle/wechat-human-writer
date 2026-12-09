#Requires -Version 5.1
param(
    [string]$SkillsRoot = "",
    [string]$AppId = "",
    [string]$AppSecret = "",
    [string]$Author = "",
    [string]$AgnesKey = "",
    [switch]$NonInteractive
)
$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

Write-Host "========================================"
Write-Host " 公众号写作发布（人味版）安装"
Write-Host "========================================"

$Source = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if ($SkillsRoot) {
    $Targets = @(Join-Path $SkillsRoot "wechat-human-writer")
} else {
    $Targets = @(Join-Path $HOME ".qoder\skills\wechat-human-writer")
    foreach ($sub in @(".claude\skills", ".codex\skills")) {
        $parent = Join-Path $HOME $sub
        if (Test-Path $parent) { $Targets += (Join-Path $parent "wechat-human-writer") }
    }
}

# Python
$pyExe = $null
$pyArgs = @()
if (Get-Command python -ErrorAction SilentlyContinue) {
    $pyExe = "python"
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    $pyExe = "py"; $pyArgs = @("-3")
}
if (-not $pyExe) {
    Write-Host "没有找到 Python。正在打开下载页面..." -ForegroundColor Yellow
    Start-Process "https://www.python.org/downloads/"
    Write-Host "安装时请勾选 Add Python to PATH，装完再双击一次 install.bat。"
    exit 1
}
$ver = (& $pyExe @pyArgs -c "import sys; print(str(sys.version_info.major)+'.'+str(sys.version_info.minor))").Trim()
$parts = $ver.Split(".")
$major = [int]$parts[0]; $minor = [int]$parts[1]
if ($major -lt 3 -or ($major -eq 3 -and $minor -lt 10)) {
    Write-Host "需要 Python 3.10 或更高版本，当前是 $ver。" -ForegroundColor Red
    exit 1
}
Write-Host "Python $ver"

Write-Host "安装 Python 依赖..."
& $pyExe @pyArgs -m pip install --user --quiet requests pyyaml
if ($LASTEXITCODE -ne 0) {
    Write-Host "依赖安装失败。请检查网络或 pip 配置。" -ForegroundColor Red
    exit 1
}

# Copy package to skill dirs
foreach ($Target in $Targets) {
    $resolved = Resolve-Path $Target -ErrorAction SilentlyContinue
    if ($resolved -and $resolved.Path -eq $Source) { continue }
    New-Item -ItemType Directory -Force -Path $Target | Out-Null
    Write-Host "复制到 $Target"
    Get-ChildItem -Path $Source -Force | Where-Object {
        $_.Name -notin @("dist", "__pycache__", ".git")
    } | ForEach-Object {
        Copy-Item $_.FullName -Destination $Target -Recurse -Force
    }
    Get-ChildItem -Path $Target -Recurse -Directory -Filter "__pycache__" -ErrorAction SilentlyContinue |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
}

$Primary = $Targets[0]
$WpYaml = Join-Path $Primary "vendor\wechat-publisher\wechat-publisher.yaml"
$AgnesCfg = Join-Path $Primary "vendor\agnes\config.json"

function Write-Utf8NoBom($Path, $Text) {
    $dir = Split-Path -Parent $Path
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    [System.IO.File]::WriteAllText($Path, $Text, (New-Object System.Text.UTF8Encoding($false)))
}

function Read-Secret($Prompt) {
    $sec = Read-Host $Prompt -AsSecureString
    if ($null -eq $sec) { return "" }
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}

if (-not (Test-Path $WpYaml)) {
    if ($NonInteractive -or $AppId -or $AppSecret) {
        $appId = $AppId
        $appSecret = $AppSecret
        $author = if ([string]::IsNullOrWhiteSpace($Author)) { "我的公众号" } else { $Author }
    } else {
        Write-Host ""
        Write-Host "公众号配置（直接回车可跳过，之后再改 $WpYaml）"
        $appId = Read-Host "AppID"
        $appSecret = Read-Secret "AppSecret（输入时不显示）"
        $author = Read-Host "作者名（可回车跳过）"
        if ([string]::IsNullOrWhiteSpace($author)) { $author = "我的公众号" }
    }
    $yml = @"
default: main

accounts:
  main:
    name: "我的公众号"
    app_id: "$appId"
    app_secret: "$appSecret"
    author: "$author"
    theme: "refined-blue"
    image_style: "hand-drawn-blue"

image_generation:
  generator: "agnes-image"
"@
    Write-Utf8NoBom $WpYaml $yml
    Write-Host "已写入公众号配置"
} else {
    Write-Host "已存在公众号配置，跳过"
}

if (-not (Test-Path $AgnesCfg)) {
    if ($NonInteractive -or $AgnesKey) {
        $agnesKey = $AgnesKey
    } else {
        Write-Host ""
        Write-Host "Agnes 配置（直接回车可跳过）"
        $agnesKey = Read-Secret "Agnes API Key（sk-开头，输入时不显示）"
    }
    $obj = [ordered]@{
        api_key     = $agnesKey
        base_url    = "https://apihub.agnes-ai.com/v1"
        image_model = "agnes-image-2.5-flash"
        video_model = "agnes-video-2.5-flash"
        timeout     = 360
    }
    Write-Utf8NoBom $AgnesCfg ($obj | ConvertTo-Json)
    Write-Host "已写入 Agnes 配置"
} else {
    Write-Host "已存在 Agnes 配置，跳过"
}

# Keep configs in sync across Qoder / Claude Code / Codex copies
foreach ($Target in $Targets) {
    if ($Target -eq $Primary) { continue }
    $dstYaml = Join-Path $Target "vendor\wechat-publisher\wechat-publisher.yaml"
    $dstJson = Join-Path $Target "vendor\agnes\config.json"
    if (-not (Test-Path $dstYaml) -and (Test-Path $WpYaml)) {
        New-Item -ItemType Directory -Force -Path (Split-Path $dstYaml) | Out-Null
        Copy-Item $WpYaml $dstYaml -Force
    }
    if (-not (Test-Path $dstJson) -and (Test-Path $AgnesCfg)) {
        New-Item -ItemType Directory -Force -Path (Split-Path $dstJson) | Out-Null
        Copy-Item $AgnesCfg $dstJson -Force
    }
}

Write-Host ""
Write-Host "运行自检..."
& $pyExe @pyArgs (Join-Path $Primary "scripts\run.py") selfcheck
$code = $LASTEXITCODE

Write-Host ""
if ($code -eq 0) {
    Write-Host "安装完成。新开一个 AI 助手会话，说：用公众号写作发布，写一篇……" -ForegroundColor Green
} else {
    Write-Host "文件已装好，但自检没通过。看上面的提示补 AppSecret、IP 白名单或 Agnes Key。" -ForegroundColor Yellow
}
exit $code