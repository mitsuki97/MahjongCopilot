# 生成"功能补丁包"：把便携包生成后新增的全部功能（全解锁/预警雷达/AI胜率等）打成补丁
# 对方拿到后：解压补丁到便携包根目录 → 双击 安装补丁.bat → 完成
$ErrorActionPreference = 'Stop'
$Src = Split-Path -Parent $MyInvocation.MyCommand.Path
$Out = Join-Path $Src 'dist_release'
$Stage = Join-Path $Out 'patch'
$Zip = Join-Path $Out 'MahjongCopilot_feature_patch.zip'

function OK($m){ Write-Host "[ ok ] $m" -ForegroundColor Green }
function Info($m){ Write-Host "[run ] $m" -ForegroundColor Cyan }

Info "Preparing feature patch..."
if (Test-Path $Stage) { Remove-Item $Stage -Recurse -Force }
New-Item -ItemType Directory -Path $Stage -Force | Out-Null

# 需要覆盖的文件（便携包 19:20 之后的所有功能改动）
$files = @(
    'game/skin_unlock.py',
    'game/warning_rules.py',
    'resources/max_data.json',
    'resources/max_data.yaml',
    'bot_manager.py',
    'mitm.py',
    'common/settings.py',
    'common/lan_str.py',
    'gui/settings_window.py',
    'run.ps1'
)
foreach ($f in $files) {
    $srcFile = Join-Path $Src ($f -replace '/','\')
    if (-not (Test-Path $srcFile)) { throw "missing source file: $f" }
    $dst = Join-Path $Stage ($f -replace '/','\')
    $dstDir = Split-Path -Parent $dst
    if (-not (Test-Path $dstDir)) { New-Item -ItemType Directory -Path $dstDir -Force | Out-Null }
    Copy-Item $srcFile -Destination $dst -Force
}
OK "copied $($files.Count) files"

# 安装脚本：把 patch 里的文件覆盖到上层目录（便携包根目录）
$install = @'
@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Installing MahjongCopilot feature patch...
echo.
echo This patch adds:
echo   - Unlock all characters/skins/outfits/titles/affinity (LOCAL visual only, BAN RISK)
echo   - Four-seat threat radar + seat badges
echo   - AI winrate analysis
echo.
echo WARNING: Unlock feature modifies game network data; LOCAL visual only;
echo          others still see your original character. MAY CAUSE ACCOUNT BAN.
echo          Use at your own risk!
echo.
pause

set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%PS%" set "PS=powershell.exe"
"%PS%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_patch.ps1"
if errorlevel 1 (
    echo.
    echo [ERROR] Patch install failed.
    pause
)
'@
Set-Content (Join-Path $Stage '安装补丁.bat') -Value $install -Encoding ASCII

$installPs = @'
$ErrorActionPreference = 'Stop'
$Patch = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $Patch   # 便携包根目录
Write-Host "[patch] Installing to: $Root" -ForegroundColor Cyan

# 覆盖文件（patch 目录里的相对路径）
Get-ChildItem (Join-Path $Patch '*') -Recurse -File | Where-Object {
    $_.Name -ne '安装补丁.bat' -and $_.Name -ne 'install_patch.ps1'
} | ForEach-Object {
    $rel = $_.FullName.Substring($Patch.Length + 1)
    $dst = Join-Path $Root $rel
    $dstDir = Split-Path -Parent $dst
    if (-not (Test-Path $dstDir)) { New-Item -ItemType Directory -Path $dstDir -Force | Out-Null }
    Copy-Item $_.FullName -Destination $dst -Force
    Write-Host "[ ok ] $rel" -ForegroundColor Green
}

# 开启皮肤解锁开关（settings.json）
$settings = Join-Path $Root 'settings.json'
if (Test-Path $settings) {
    $json = Get-Content $settings -Raw -Encoding UTF8 | ConvertFrom-Json
    $json | Add-Member -NotePropertyName 'enable_skin_unlock' -NotePropertyValue $true -Force
    # 确保其他新设置项存在
    $defaults = @{
        'warning_display'='radar'; 'enable_warning_engine'=$true;
        'hud_show_shanten_ukeire'=$true; 'hud_show_danger'=$true;
        'hud_show_suit_warning'=$true; 'hud_show_winrate'=$true
    }
    foreach ($k in $defaults.Keys) {
        if (-not ($json.PSObject.Properties.Name -contains $k)) {
            $json | Add-Member -NotePropertyName $k -NotePropertyValue $defaults[$k] -Force
        }
    }
    ($json | ConvertTo-Json -Depth 10) | Set-Content $settings -Encoding UTF8
    Write-Host "[ ok ] settings.json: skin unlock ENABLED" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "[patch] DONE. Restart MahjongCopilot (double-click 一键运行.bat)." -ForegroundColor Green
Read-Host "Press Enter to exit"
'@
Set-Content (Join-Path $Stage 'install_patch.ps1') -Value $installPs -Encoding UTF8

Info "Compressing..."
if (Test-Path $Zip) { Remove-Item $Zip -Force }
Compress-Archive -Path (Join-Path $Stage '*') -DestinationPath $Zip -CompressionLevel Optimal
$size = (Get-Item $Zip).Length / 1KB
OK ("Patch ready: {0} ({1:N0} KB)" -f $Zip, $size)

# 验证
Add-Type -AssemblyName System.IO.Compression.FileSystem
$a = [System.IO.Compression.ZipFile]::OpenRead($Zip)
$names = $a.Entries | ForEach-Object { $_.FullName }
$a.Dispose()
foreach ($f in $files + @('安装补丁.bat','install_patch.ps1')) {
    if (-not ($names -match ([regex]::Escape(($f -replace '/','\'))))) { Write-Host "[warn] missing: $f" -ForegroundColor Yellow }
}
OK "verification done"
