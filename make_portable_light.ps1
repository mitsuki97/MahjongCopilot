# 生成轻量绿色便携包：源码 + venv（已剥离 torch / onnx / Chromium）
#
# 体积策略（目标 < 150 MB）：
#   排除 torch(1.2G) / sympy(73M) / networkx(18M) / onnx(54M) / Chromium(286M)
#   保留 onnxruntime(54M) —— 推理靠它
#   浏览器靠系统 Edge/Chrome（settings 默认 browser_channel=msedge，失败自动回退）
#
# 前置（打包机执行，产物要跟着走）：
#   .venv-test\Scripts\python.exe scripts\export_onnx.py models\mortal_official.pth
#
# 用法: powershell -ExecutionPolicy Bypass -File make_portable.ps1
$ErrorActionPreference = 'Stop'
$Src = Split-Path -Parent $MyInvocation.MyCommand.Path
$Out = Join-Path $Src 'dist_release'
$Stage = Join-Path $Out 'MahjongCopilot'
$Zip = Join-Path $Out 'MahjongCopilot_portable.zip'

function OK($m){ Write-Host "[ ok ] $m" -ForegroundColor Green }
function Info($m){ Write-Host "[run ] $m" -ForegroundColor Cyan }
function Warn($m){ Write-Host "[warn] $m" -ForegroundColor Yellow }

Info "Preparing LIGHT portable package (no torch / no onnx / no Chromium)..."
if (Test-Path $Stage) { Remove-Item $Stage -Recurse -Force }
New-Item -ItemType Directory -Path $Stage -Force | Out-Null

# ---- 1. copy source ----
Info "Copying source..."
$exclude = @('.git','__pycache__','log','replays','browser_data','mitm_config','static_cache',
             'dist','build','dist_release','temp','test','dev_docs','.agent-teams','_sanma_work',
             'models','*.pyc','*.log','*.bak','*.gz','tmp')
Get-ChildItem $Src -Force | Where-Object {
    $name = $_.Name
    -not ($exclude -contains $name) -and
    -not ($_.Extension -in @('.pyc','.log','.bak','.gz')) -and
    $name -ne 'settings.json'
} | ForEach-Object {
    Copy-Item $_.FullName -Destination $Stage -Recurse -Force
}
OK "source copied"

# ---- 2. venv, 但剥离大依赖 ----
Info "Copying .venv-test (pruning torch/onnx/Chromium/sympy/networkx)..."
$venvSrc = Join-Path $Src '.venv-test'
if (-not (Test-Path $venvSrc)) { throw ".venv-test not found: $venvSrc" }
$venvDst = Join-Path $Stage '.venv-test'

# robocopy 支持排除目录，比 Copy-Item 快且可控
$sp = 'Lib\site-packages'
$excludeDirs = @(
    "$sp\torch", "$sp\torchgen", "$sp\functorch", "$sp\sympy", "$sp\networkx",
    "$sp\onnx", "$sp\torchaudio", "$sp\torchvision",
    "$sp\hf_xet", "$sp\tokenizers",
    "$sp\playwright\driver\package\.local-browsers"
)
$rcArgs = @($venvSrc, $venvDst, '/E', '/NFL', '/NDL', '/NJH', '/NJS', '/nc', '/ns', '/np')
foreach ($d in $excludeDirs) { $rcArgs += @('/XD', (Join-Path $venvSrc $d)) }
& robocopy @rcArgs | Out-Null
# robocopy 返回码 0-7 都算成功
if ($LASTEXITCODE -ge 8) { throw "robocopy failed with code $LASTEXITCODE" }
OK "venv copied (pruned)"

# 二次清理：pip 缓存、__pycache__、测试目录
Info "Secondary cleanup..."
Get-ChildItem $venvDst -Recurse -Directory -Filter '__pycache__' -ErrorAction SilentlyContinue |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
foreach ($junk in @('pip','setuptools','wheel','pkg_resources','_distutils_hack')) {
    $p = Join-Path $venvDst "Lib\site-packages\$junk"
    if (Test-Path $p) { Remove-Item $p -Recurse -Force -ErrorAction SilentlyContinue }
}
Get-ChildItem $venvDst -Recurse -Directory -Filter 'tests' -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -like '*\site-packages\*' } |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
# 二次兜底：确保大依赖确实不在（robocopy 排除失败时这里能挡住体积）
foreach ($big in @('torch','torchgen','functorch','sympy','networkx','onnx',
                   'torchaudio','torchvision','hf_xet','tokenizers')) {
    $p = Join-Path $venvDst "Lib\site-packages\$big"
    if (Test-Path $p) { Remove-Item $p -Recurse -Force -ErrorAction SilentlyContinue; Write-Host "  [prune] $big" }
}
$lb = Join-Path $venvDst 'Lib\site-packages\playwright\driver\package\.local-browsers'
if (Test-Path $lb) { Remove-Item $lb -Recurse -Force -ErrorAction SilentlyContinue; Write-Host "  [prune] local-browsers" }
OK "cleanup done"

# ---- 3. models/ + ONNX 产物 ----
Info "Creating models/ and copying ONNX artifacts if present..."
$modelsDir = Join-Path $Stage 'models'
New-Item -ItemType Directory -Path $modelsDir -Force | Out-Null
$onnxSrc = Join-Path $Src 'models\mortal_official.onnx'
$metaSrc = Join-Path $Src 'models\mortal_official.json'
if ((Test-Path $onnxSrc) -and (Test-Path $metaSrc)) {
    Copy-Item $onnxSrc $modelsDir -Force
    Copy-Item $metaSrc  $modelsDir -Force
    OK ("ONNX model bundled: {0:N1} MB" -f ((Get-Item $onnxSrc).Length / 1MB))
} else {
    Warn "ONNX model NOT found. Run: .venv-test\Scripts\python.exe scripts\export_onnx.py models\mortal_official.pth"
}
$placeholderText = @'
把 .pth 模型放进本文件夹（仅当你想用 torch 后端时才需要）。
本包默认使用 ONNX 后端，已内置 mortal_official.onnx；如果你收到的是 .pth，
请自行导出：.venv-test\Scripts\python.exe scripts\export_onnx.py models\<你的模型>.pth
'@
Set-Content (Join-Path $modelsDir '模型说明.txt') -Value $placeholderText -Encoding UTF8

# ---- 4. clean settings（轻量默认值）----
Info "Writing clean settings.json..."
$clean = @'
{
    "update_url": "https://update.mjcopilot.com",
    "auto_launch_browser": true,
    "gui_set_dpi": true,
    "browser_width": 1920,
    "browser_height": 1080,
    "ms_url": "https://game.maj-soul.com/1/",
    "enable_chrome_ext": false,
    "browser_channel": "msedge",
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
    "model_device": "cpu",
    "model_backend": "onnx",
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
OK "settings.json (onnx backend, msedge browser)"

# ---- 5. README ----
Info "Writing README.txt..."
$readme = @'
MahjongCopilot - 轻量绿色便携版
================================

体积优化说明:
  本包已剥离 torch / onnx / 自带 Chromium，改用
    - ONNX Runtime 推理（约 54MB，替代 torch 1.2GB）
    - 系统 Edge / Chrome 浏览器（替代自带 Chromium 286MB）

启动:
  1. 双击 一键运行.bat
     首次会弹 UAC，点"是"（安装 MITM 根证书）
  2. 程序会用系统 Edge 打开雀魂，登录即可用
     （没装 Edge/Chrome 会自动回退；此时请自行安装其一）

要求:
  - Windows 10/11 x64
  - 已安装 Microsoft Edge（Win10/11 默认自带）或 Google Chrome
  - 首次运行需联网访问雀魂

自带模型:
  models\mortal_official.onnx + .json 已内置，开箱即用。
  想换模型: 用 scripts\export_onnx.py 导出你自己的 .pth 后替换同名文件。

可选: 想用回 torch 后端
  pip 安装 torch 后，把设置里"推理后端"改回 torch，并放入 .pth 模型。

注意:
  - 第三方辅助可能违反游戏服务条款，风险自负
  - 解压路径建议不含中文/空格

文档:
  AGENTS.md             AI 调试入口（红线/速查表/验证命令）
  docs\ARCHITECTURE.md  架构、线程模型、数据流
  docs\DEBUGGING.md     按症状排查手册
  docs\CONFIGURATION.md 全量设置项说明
'@
Set-Content (Join-Path $Stage 'README.txt') -Value $readme -Encoding UTF8
OK "README written"

# ---- 6. compress ----
Info "Compressing..."
if (Test-Path $Zip) { Remove-Item $Zip -Force }
Compress-Archive -Path (Join-Path $Stage '*') -DestinationPath $Zip -CompressionLevel Optimal
$size = (Get-Item $Zip).Length / 1MB
OK ("Package ready: {0} ({1:N0} MB)" -f $Zip, $size)
Write-Host "note: Chinese filenames may display garbled in PowerShell output but are stored correctly."

# ---- 7. verify ----
Info "Verifying..."
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [System.IO.Compression.ZipFile]::OpenRead($Zip)
$names = $archive.Entries | ForEach-Object { $_.FullName }
$archive.Dispose()

$required = @('main.py','run.ps1','一键运行.bat','.venv-test\Scripts\python.exe',
              'settings.json','README.txt','AGENTS.md','agent.md',
              'docs\ARCHITECTURE.md','docs\DEBUGGING.md','docs\CONFIGURATION.md',
              'scripts\export_onnx.py','requirements.txt','requirements-lite.txt',
              'models\mortal_official.onnx','models\mortal_official.json')
foreach ($f in $required) {
    if (-not ($names -match ([regex]::Escape($f)))) { Warn "MISSING: $f" }
}

# 必须**不含**的大依赖（轻量包的核心约束）
$forbidden = $names | Where-Object {
    $_ -match '^\.venv-test\\Lib\\site-packages\\(torch|sympy|networkx|onnx)\\' -or
    $_ -match 'local-browsers' -or
    $_ -match '\.pth$'
}
if ($forbidden) {
    $sample = ($forbidden | Select-Object -First 3) -join '; '
    Warn ("FORBIDDEN CONTENT ({0} entries), e.g.: {1}" -f $forbidden.Count, $sample)
}
else { OK "no torch/onnx/sympy/networkx/Chromium/.pth in package" }

$bad = $names | Where-Object { $_ -match '^replays/|^browser_data/|^mitm_config/|^log/' }
if ($bad) { Warn "SENSITIVE FILES: $($bad -join ', ')" } else { OK "no sensitive data" }

OK "done"
