@echo off
setlocal
chcp 65001 >nul
title Term Practice
cd /d "%~dp0"
set "PYTHON=%~dp0services\api\.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
  echo [Term Practice] Local Python environment not found:
  echo   %PYTHON%
  echo Please keep the services\api\.venv folder or reinstall dependencies per README.
  pause
  exit /b 1
)
pushd "%~dp0services\api"
"%PYTHON%" -m app.local_server
set "EXIT_CODE=%ERRORLEVEL%"
popd
if not "%EXIT_CODE%"=="0" pause
exit /b %EXIT_CODE%
