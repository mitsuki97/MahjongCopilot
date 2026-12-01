# MahjongCopilot one-click launcher
# Handles: leftover-process cleanup, playwright browser path, deps, admin elevation, detached start, verification.
param([switch]$Elevated)

$ErrorActionPreference = 'SilentlyContinue'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$Py     = Join-Path $Root '.venv-test\Scripts\python.exe'
$Main   = Join-Path $Root 'main.py'
$Port   = 11018

function Write-Step($msg) { Write-Host "[run] $msg" -ForegroundColor Cyan }
function Write-Ok($msg)   { Write-Host "[ ok ] $msg" -ForegroundColor Green }
function Write-Warn($msg) { Write-Host "[warn] $msg" -ForegroundColor Yellow }
function Write-Err($msg)  { Write-Host "[ERR ] $msg" -ForegroundColor Red }

# ---- 1. plain python (no venv) ----
if (-not (Test-Path $Py)) {
    Write-Err "venv not found: $Py"
    Write-Err "Create it first: python -m venv .venv-test"
    Read-Host "Press Enter to exit"
    exit 1
}

# ---- 2. elevation (MITM cert install needs admin) ----
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
            ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin -and -not $Elevated) {
    Write-Step 'Requesting admin privileges (for MITM cert)...'
    try {
        Start-Process -FilePath 'powershell.exe' `
            -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass',
                            '-File', ('"' + $MyInvocation.MyCommand.Path + '"'), '-Elevated') `
            -WorkingDirectory $Root -Verb RunAs -Wait
    } catch {
        Write-Warn "Elevation declined or failed: $_"
        Write-Warn 'Continuing without admin; cert may already be installed.'
    }
    exit 0
}

# ---- 3. kill leftover main.py processes (port conflicts) ----
Write-Step 'Cleaning up leftover MahjongCopilot processes...'
$leftovers = Get-CimInstance Win32_Process -Filter "name='python.exe'" | Where-Object {
    $_.CommandLine -like '*MahjongCopilot*main.py*'
}
foreach ($p in $leftovers) {
    Write-Step "  stopping stale PID $($p.ProcessId)"
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
}
if ($leftovers) { Start-Sleep -Seconds 2; Write-Ok 'stale processes cleared' }
else { Write-Ok 'no stale processes' }

# ---- 4. playwright browser path (persist for child processes) ----
$env:PLAYWRIGHT_BROWSERS_PATH = '0'
[Environment]::SetEnvironmentVariable('PLAYWRIGHT_BROWSERS_PATH', '0', 'User')
Write-Ok 'PLAYWRIGHT_BROWSERS_PATH=0'

# ---- 5. deps ----
Write-Step 'Checking dependencies...'
$depCheck = & $Py -c "
import importlib.util
mods=['torch','numpy','PIL','mitmproxy','playwright','requests','riichi','tkhtmlview']
missing=[m for m in mods if importlib.util.find_spec(m) is None]
print('DEPS_MISSING:' + ','.join(missing))
" 2>$null
if ($LASTEXITCODE -ne 0 -or (-not $depCheck.Contains('DEPS_MISSING:')) -or
    ($depCheck -notmatch 'DEPS_MISSING:\s*$')) {
    Write-Warn 'Some dependencies missing; installing...'
    & $Py -m pip install torch==2.4.1 --index-url https://download.pytorch.org/whl/cpu
    & $Py -m pip install numpy pillow requests tkhtmlview protobuf mitmproxy playwright
    & $Py -m pip install riichi --find-links https://github.com/shinkuan/Akagi/releases/expanded_assets/v0.1.1-libriichi
}
Write-Ok 'dependencies ready'

# ---- 6. launch detached ----
Write-Step 'Starting MahjongCopilot...'
$proc = Start-Process -FilePath $Py -ArgumentList ('"' + $Main + '"') `
    -WorkingDirectory $Root -PassThru
Write-Ok "launched PID $($proc.Id)"

# ---- 7. verify ----
Start-Sleep -Seconds 8
$alive = Get-CimInstance Win32_Process -Filter "name='python.exe'" | Where-Object {
    $_.CommandLine -like '*MahjongCopilot*main.py*'
}
if ($alive) {
    Write-Ok 'MahjongCopilot is running:'
    foreach ($p in $alive) {
        $win = (Get-Process -Id $p.ProcessId -ErrorAction SilentlyContinue).MainWindowTitle
        Write-Host "       PID $($p.ProcessId)  window: $win"
    }
} else {
    Write-Err 'process not alive - check log/ folder'
}

$listen = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($listen) { Write-Ok "MITM proxy listening on 127.0.0.1:$Port" }
else { Write-Warn "port $Port not listening (Vision mode or MITM disabled - check settings)" }

Write-Host ''
Write-Step 'Log: log\majsoul_copilot_*.log (newest)'
$latest = Get-ChildItem (Join-Path $Root 'log') -Filter '*.log' -ErrorAction SilentlyContinue |
          Sort-Object LastWriteTime -Descending | Select-Object -First 1
if ($latest) { Write-Host "       $($latest.FullName)" }
