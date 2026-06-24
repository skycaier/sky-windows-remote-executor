@echo off
setlocal
cd /d "%~dp0"

if "%WRE_DATA_DIR%"=="" set "WRE_DATA_DIR=%CD%\.wre-data"
if "%WRE_PORT%"=="" set "WRE_PORT=8765"

set "PYTHON_EXE=%WRE_PYTHON%"
if "%PYTHON_EXE%"=="" set "PYTHON_EXE=%CD%\venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=python"

chcp 65001 >nul 2>&1
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1

echo [%time%] Starting Sky Windows Remote Executor on port %WRE_PORT%...
"%PYTHON_EXE%" -u "%CD%\windows_remote_executor.py"
echo [%time%] Executor stopped.
