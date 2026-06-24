@echo off
setlocal
cd /d "%~dp0"

if "%WRE_DATA_DIR%"=="" set "WRE_DATA_DIR=%CD%\.wre-data"
set "PYTHON_EXE=%WRE_PYTHON%"
if "%PYTHON_EXE%"=="" set "PYTHON_EXE=%CD%\venv\Scripts\pythonw.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=pythonw"

start "" "%PYTHON_EXE%" "%CD%\windows_remote_executor.py"
