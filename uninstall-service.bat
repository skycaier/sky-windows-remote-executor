@echo off
setlocal
title Uninstall Sky Windows Remote Executor Service
cd /d "%~dp0"

if "%WRE_SERVICE_NAME%"=="" set "WRE_SERVICE_NAME=SkyWindowsRemoteExecutor"
set "NSSM_EXE=%CD%\nssm.exe"
if not exist "%NSSM_EXE%" set "NSSM_EXE=nssm.exe"

echo ============================================
echo   Uninstall %WRE_SERVICE_NAME% Service
echo ============================================
echo.

:: Check admin
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Please run as Administrator!
    pause
    exit /b 1
)

:: Check if service exists
"%NSSM_EXE%" status "%WRE_SERVICE_NAME%" >nul 2>&1
if %errorlevel% neq 0 (
    echo [INFO] Service %WRE_SERVICE_NAME% not found. Nothing to do.
    pause
    exit /b
)

:: Stop
echo [INFO] Stopping service...
net stop "%WRE_SERVICE_NAME%" >nul 2>&1
timeout /t 2 >nul

:: Remove
echo [INFO] Removing service...
"%NSSM_EXE%" remove "%WRE_SERVICE_NAME%" confirm
if %errorlevel% equ 0 (
    echo [OK] Service %WRE_SERVICE_NAME% removed.
) else (
    echo [ERROR] Failed to remove service!
)

pause
