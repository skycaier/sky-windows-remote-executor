@echo off
setlocal
title Sky Windows Remote Executor
cd /d "%~dp0"

if "%WRE_SERVICE_NAME%"=="" set "WRE_SERVICE_NAME=SkyWindowsRemoteExecutor"
if "%WRE_PORT%"=="" set "WRE_PORT=8765"

chcp 65001 >nul 2>&1
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1

netstat -ano | findstr ":%WRE_PORT%.*LISTENING" >nul 2>&1
if %errorlevel% equ 0 (
    echo [OK] Executor already listening on port %WRE_PORT%, opening browser...
    start http://localhost:%WRE_PORT%
    exit /b 0
)

echo [INFO] Starting %WRE_SERVICE_NAME% service...
net start "%WRE_SERVICE_NAME%"
if %errorlevel% equ 0 (
    echo [OK] Service started.
    start http://localhost:%WRE_PORT%
    exit /b 0
)

echo [WARN] Service start failed. Running foreground process instead.
call "%CD%\start-dev.bat"
