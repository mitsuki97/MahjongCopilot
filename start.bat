@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "PY=%~dp0.venv-test\Scripts\python.exe"
set "MAIN=%~dp0main.py"

if not exist "%PY%" (
    echo [ERROR] Python venv not found: %PY%
    pause
    exit /b 1
)

"%PY%" -c "import torch" >nul 2>&1
if errorlevel 1 (
    echo [INFO] Installing torch CPU version, please wait...
    "%PY%" -m pip install torch==2.4.1 --index-url https://download.pytorch.org/whl/cpu
)

"%PY%" -c "import numpy, PIL" >nul 2>&1
if errorlevel 1 (
    echo [INFO] Installing numpy/pillow...
    "%PY%" -m pip install numpy pillow
)

"%PY%" -c "import tkhtmlview" >nul 2>&1
if errorlevel 1 (
    echo [INFO] Installing tkhtmlview...
    "%PY%" -m pip install tkhtmlview
)

net session >nul 2>&1
if errorlevel 1 (
    echo [INFO] Requesting admin privileges, please click YES in the popup...
    powershell -NoProfile -Command "Start-Process -FilePath '%PY%' -ArgumentList '%MAIN%' -WorkingDirectory '%~dp0' -Verb RunAs"
    exit /b 0
)

echo [START] MahjongCopilot...
"%PY%" "%MAIN%"
pause
