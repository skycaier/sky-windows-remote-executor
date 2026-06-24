@echo off
setlocal
title Install Sky Windows Remote Executor Service
cd /d "%~dp0"

if "%WRE_SERVICE_NAME%"=="" set "WRE_SERVICE_NAME=SkyWindowsRemoteExecutor"
if "%WRE_PORT%"=="" set "WRE_PORT=8765"
if "%WRE_LOG_DIR%"=="" set "WRE_LOG_DIR=%ProgramData%\%WRE_SERVICE_NAME%\logs"
if "%WRE_DATA_DIR%"=="" set "WRE_DATA_DIR=%ProgramData%\%WRE_SERVICE_NAME%"

set "NSSM_EXE=%CD%\nssm.exe"
if not exist "%NSSM_EXE%" set "NSSM_EXE=nssm.exe"
where "%NSSM_EXE%" >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] NSSM was not found.
    echo         Install NSSM and put nssm.exe on PATH, or copy nssm.exe next to this script.
    echo         Download: https://nssm.cc/download
    pause
    exit /b 1
)

set "PYTHON_EXE=%WRE_PYTHON%"
if "%PYTHON_EXE%"=="" set "PYTHON_EXE=%CD%\venv\Scripts\python.exe"

echo ============================================
echo   Install %WRE_SERVICE_NAME% Service (port %WRE_PORT%)
echo ============================================
echo.

net session >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Please run as Administrator!
    pause
    exit /b 1
)

"%NSSM_EXE%" status "%WRE_SERVICE_NAME%" >nul 2>&1
if %errorlevel% equ 0 (
    echo [WARN] Service already exists.
    choice /c YN /m "Reinstall? (Y/N) "
    if errorlevel 2 exit /b
    net stop "%WRE_SERVICE_NAME%" >nul 2>&1
    "%NSSM_EXE%" remove "%WRE_SERVICE_NAME%" confirm >nul 2>&1
)

if not exist "%WRE_LOG_DIR%" mkdir "%WRE_LOG_DIR%"

echo [INFO] Installing...
"%NSSM_EXE%" install "%WRE_SERVICE_NAME%" "%PYTHON_EXE%"
"%NSSM_EXE%" set "%WRE_SERVICE_NAME%" AppParameters "-u ""%CD%\windows_remote_executor.py"""
"%NSSM_EXE%" set "%WRE_SERVICE_NAME%" AppDirectory "%CD%"
"%NSSM_EXE%" set "%WRE_SERVICE_NAME%" Start SERVICE_AUTO_START
"%NSSM_EXE%" set "%WRE_SERVICE_NAME%" AppEnvironmentExtra WRE_SERVICE_NAME=%WRE_SERVICE_NAME% WRE_PORT=%WRE_PORT% WRE_DATA_DIR=%WRE_DATA_DIR% WRE_LOG_DIR=%WRE_LOG_DIR%
"%NSSM_EXE%" set "%WRE_SERVICE_NAME%" AppStdout "%WRE_LOG_DIR%\service.log"
"%NSSM_EXE%" set "%WRE_SERVICE_NAME%" AppStderr "%WRE_LOG_DIR%\service-error.log"
"%NSSM_EXE%" set "%WRE_SERVICE_NAME%" AppRotateFiles 1
"%NSSM_EXE%" set "%WRE_SERVICE_NAME%" AppRotateOnline 1
"%NSSM_EXE%" set "%WRE_SERVICE_NAME%" AppRotateBytes 10485760
"%NSSM_EXE%" set "%WRE_SERVICE_NAME%" Description "Sky Windows Remote Executor"

echo [INFO] Starting service...
net start "%WRE_SERVICE_NAME%"
if %errorlevel% neq 0 (
    echo [ERROR] Failed to start!
    pause
    exit /b 1
)

timeout /t 2 >nul
echo [OK] Service running on port %WRE_PORT%!
start http://localhost:%WRE_PORT%
pause
