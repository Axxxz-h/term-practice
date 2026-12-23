@echo off
setlocal
chcp 65001 >nul
title Term Practice Setup
cd /d "%~dp0"
set "API_DIR=%~dp0services\api"
set "PYTHON=%API_DIR%\.venv\Scripts\python.exe"

where python >nul 2>nul
if errorlevel 1 (
  echo [Term Practice] Python 3.12, 3.13 or 3.14 is required.
  echo Install it from https://www.python.org/downloads/ and enable "Add python.exe to PATH".
  pause
  exit /b 1
)

python -c "import sys; sys.exit(0 if (3, 12) <= sys.version_info[:2] < (3, 15) else 1)"
if errorlevel 1 (
  echo [Term Practice] Select Python 3.12, 3.13 or 3.14 in PATH and retry.
  pause
  exit /b 1
)

if not exist "%PYTHON%" (
  echo [Term Practice] Creating local Python environment...
  python -m venv "%API_DIR%\.venv"
  if errorlevel 1 (
    echo [Term Practice] Could not create the virtual environment.
    pause
    exit /b 1
  )
)

echo [Term Practice] Installing dependencies. This needs internet access only once...
"%PYTHON%" -m pip install --upgrade pip
if errorlevel 1 goto :failed
"%PYTHON%" -m pip install -e "%API_DIR%"
if errorlevel 1 goto :failed

echo.
echo [Term Practice] Setup complete. Double-click "启动期末练场.bat" to start.
pause
exit /b 0

:failed
echo.
echo [Term Practice] Setup failed. Check the error above and run this file again.
pause
exit /b 1
