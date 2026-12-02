# 生成 B1 绿色便携包：源码 + .venv-test（模型外置，由用户单独发送）
# 用法: powershell -ExecutionPolicy Bypass -File make_portable.ps1
$ErrorActionPreference = 'Stop'
$Src = Split-Path -Parent $MyInvocation.MyCommand.Path
$Out = Join-Path $Src 'dist_release'
$Stage = Join-Path $Out 'MahjongCopilot'
$Zip = Join-Path $Out 'MahjongCopilot_portable.zip'

function OK($m){ Write-Host "[ ok ] $m" -ForegroundColor Green }
function Info($m){ Write-Host "[run ] $m" -ForegroundColor Cyan }
function Warn($m){ Write-Host "[warn] $m" -ForegroundColor Yellow }

Info "Preparing portable package (source + venv, NO model)..."
if (Test-Path $Stage) { Remove-Item $Stage -Recurse -Force }
New-Item -ItemType Directory -Path $Stage -Force | Out-Null

# ---- 1. copy source (exclude heavy/sensitive/irrelevant) ----
Info "Copying source..."
$exclude = @('.git','__pycache__','log','replays','browser_data','mitm_config',
             'dist','build','dist_release','temp','test','dev_docs','.agent-teams',
             'models','*.pyc','*.log','*.bak')
Get-ChildItem $Src -Force | Where-Object {
    $name = $_.Name
    -not ($exclude -contains $name) -and
    -not ($_.Extension -in @('.pyc','.log','.bak')) -and
    $name -ne 'settings.json'
} | ForEach-Object {
    Copy-Item $_.FullName -Destination $Stage -Recurse -Force
}
OK "source copied"

# ---- 2. venv (the big part) ----
Info "Copying .venv-test (this is ~1.7GB, may take a while)..."
$venvSrc = Join-Path $Src '.venv-test'
if (-not (Test-Path $venvSrc)) { throw ".venv-test not found: $venvSrc" }
Copy-Item $venvSrc -Destination (Join-Path $Stage '.venv-test') -Recurse -Force
OK "venv copied"

# ---- 3. empty models dir + clean settings ----
Info "Creating models/ with a placeholder and clean settings.json..."
$modelsDir = Join-Path $Stage 'models'
New-Item -ItemType Directory -Path $modelsDir -Force | Out-Null
# 空目录不会被 zip 保留，放一个说明文件确保 models/ 出现在包里
$placeholderText = @'
把收到的 .pth 模型文件放进本文件夹。
默认文件名: mortal_official.pth
若文件名不同，请在程序设置里改"本地模型文件(四麻)"。
'@
Set-Content (Join-Path $modelsDir '把模型文件放这里.txt') -Value $placeholderText -Encoding UTF8
# 用户把模型单发，放进 models/ 即可；默认名 mortal_official.pth
$clean = @'
{
    "update_url": "https://update.mjcopilot.com",
    "auto_launch_browser": true,
    "gui_set_dpi": true,
    "browser_width": 1280,
    "browser_height": 720,
    "ms_url": "https://game.maj-soul.com/1/",
    "enable_chrome_ext": false,
    "browser_channel": "bundled",
    "mitm_port": 11018,
    "enable_mitm": true,
    "vision_root": "",
    "upstream_proxy": "",
    "enable_proxinject": false,
    "inject_process_name": "jantama_mahjongsoul",
    "language": "ZHS",
    "enable_overlay": true,
    "hud_style": "card",
    "hud_theme": "azure",
    "hud_opacity": 0.62,
    "hud_scale": 1.0,
    "hud_offset_x": 0,
    "hud_offset_y": 0,
    "hud_panel_mode": "drag",
    "hud_panel_positions": {},
    "fullscreen_browser": false,
    "hud_show_shanten_ukeire": true,
    "hud_show_danger": true,
    "hud_show_suit_warning": true,
    "hud_show_score": false,
    "hud_show_winrate": true,
    "hud_data_mode": "realtime",
    "enable_replay": true,
    "enable_warning_engine": true,
    "warning_display": "radar",
    "alert_turn": 8,
    "enable_skin_unlock": false,
    "skin_unlock_fast": true,
    "skin_unlock_prewarm": true,
    "static_cache_enabled": true,
    "enable_emoji_unlock": false,
    "model_type": "Local",
    "model_file": "mortal_official.pth",
    "model_file_3p": "",
    "model_device": "auto",
    "model_backend": "torch",
    "akagi_ot_url": "",
    "akagi_ot_apikey": "",
    "mjapi_url": "http://127.0.0.1:4001",
    "mjapi_user": "",
    "mjapi_secret": "",
    "mjapi_models": [],
    "mjapi_model_select": "baseline",
    "enable_automation": false,
    "auto_idle_move": true,
    "auto_random_move": true,
    "auto_reply_emoji_rate": 0.1,
    "auto_emoji_intervel": 5.0,
    "auto_dahai_drag": true,
    "ai_randomize_choice": 2,
    "delay_random_lower": 1.1,
    "delay_random_upper": 1.6,
    "auto_retry_interval": 1.5,
    "auto_join_game": false,
    "auto_join_level": 0,
    "auto_join_mode": "4E"
}
'@
Set-Content (Join-Path $Stage 'settings.json') -Value $clean -Encoding UTF8
OK "settings.json (clean, no secrets)"

# ---- 4. README ----
$readme = @'
MahjongCopilot - 绿色便携版（模型外置）
=========================================

启动:
  1. 把你收到的模型文件 (.pth) 放进本目录的 models\ 文件夹
     默认文件名: mortal_official.pth（若名字不同，在设置里改"本地模型文件"）
  2. 双击 一键运行.bat
     首次会弹 UAC，点"是"（安装 MITM 根证书）
  3. 程序会自动打开浏览器，登录雀魂网页版即可用

特点:
  - 已内置 Python 环境，无需联网安装
  - 可选系统 Edge/Chrome（设置→浏览器内核），不用额外下载浏览器
  - MITM 证书只装本机，流量只在本地代理，不上传
  - 首次运行需能联网访问雀魂

可选优化:
  - 推理后端可改 onnx（体积 1.2GB -> 54MB，速度更快）
    先运行: .venv-test\Scripts\python.exe scripts\export_onnx.py models\mortal_official.pth
    再在设置里把"推理后端"改成 onnx 或 auto，重启程序
  - 全解锁功能默认关闭（设置里勾选"解锁全角色/皮肤"，需重启）

注意:
  - 第三方辅助可能违反游戏服务条款，风险自负
  - 解压路径建议不含中文/空格（避免部分工具路径问题）

文档:
  AGENTS.md             AI 调试入口（红线/速查表/验证命令）
  docs\ARCHITECTURE.md  架构、线程模型、数据流
  docs\DEBUGGING.md     按症状排查手册
  docs\CONFIGURATION.md 全量设置项说明
  agent.md              装机备忘（依赖/证书踩坑）
'@
Set-Content (Join-Path $Stage 'README.txt') -Value $readme -Encoding UTF8
OK "README written"

# ---- 5. sanitize secrets in source (defensive) ----
Info "Sanitizing source..."
Get-ChildItem $Stage -Recurse -Include '*.py' | ForEach-Object {
    $c = Get-Content $_.FullName -Raw -Encoding UTF8
    $c2 = $c -replace '密码:\s*\S+', '密码: <removed>'
    if ($c2 -ne $c) { Set-Content $_.FullName -Value $c2 -Encoding UTF8 }
}
OK "sanitized"

# ---- 6. compress ----
Info "Compressing (this will take several minutes, ~1.3GB)..."
if (Test-Path $Zip) { Remove-Item $Zip -Force }
Compress-Archive -Path (Join-Path $Stage '*') -DestinationPath $Zip -CompressionLevel Optimal
$size = (Get-Item $Zip).Length / 1MB
OK ("Package ready: {0} ({1:N0} MB)" -f $Zip, $size)
Write-Host "note: Chinese filenames may display garbled in PowerShell output but are stored correctly in the zip."

# ---- 7. verify ----
Info "Verifying..."
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [System.IO.Compression.ZipFile]::OpenRead($Zip)
$names = $archive.Entries | ForEach-Object { $_.FullName }
$archive.Dispose()
$required = @('main.py','run.ps1','一键运行.bat',
              '.venv-test\Scripts\python.exe','settings.json',
              'README.txt','AGENTS.md','agent.md',
              'docs\ARCHITECTURE.md','docs\DEBUGGING.md',
              'docs\CONFIGURATION.md',
              'scripts\export_onnx.py','requirements.txt',
              'requirements-lite.txt')
foreach ($f in $required) {
    if (-not ($names -match ([regex]::Escape($f)))) { Warn "MISSING: $f" }
}
# 确认没有模型和敏感目录被带走
$bad = $names | Where-Object { $_ -match '^(models/|models\\).*\.pth$|^replays/|^browser_data/|^mitm_config/' }
if ($bad) { Warn "SENSITIVE FILES IN PACKAGE: $($bad -join ', ')" }
else { OK "no model / no sensitive data in package" }
OK "done"
