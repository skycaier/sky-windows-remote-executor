# AGENTS.md

Repository guidance for agentic coding tools.

## Project Overview

Sky Windows Remote Executor is a Windows-hosted FastAPI service with REST,
WebSocket, Web UI, and MCP `/mcp` interfaces. The main module is
`windows_remote_executor.py`.

The service is powerful: it can run commands, edit files, manage Windows
services, inspect processes, read/write registry values, create scheduled
tasks, and interact with the desktop. Keep the default localhost-only security
stance unless the user explicitly asks for a trusted remote deployment.

## Run

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -u windows_remote_executor.py
```

Batch helpers:

- `start-dev.bat`
- `start-silent.bat`
- `start-service.bat`
- `install-service.bat`
- `uninstall-service.bat`

Default URL: `http://localhost:8765`

## Configuration

Runtime settings come from environment variables. Important ones:

- `WRE_HOST`, default `127.0.0.1`
- `WRE_PORT`, default `8765`
- `WRE_SERVICE_NAME`, default `SkyWindowsRemoteExecutor`
- `WRE_DATA_DIR`, default `%ProgramData%\SkyWindowsRemoteExecutor`
- `WRE_LOG_DIR`, `WRE_UPLOAD_DIR`, `WRE_TEMP_DIR`

Do not reintroduce machine-specific paths, private IP addresses, passwords, or
tokens into tracked files.

## Architecture

- `windows_remote_executor.py` - main FastAPI app, REST endpoints, WebSockets,
  MCP JSON-RPC dispatch, task management, transfer tickets, and service helpers.
- `ui_v32.html` - vanilla JavaScript Web UI served at `/`.
- `tools/mcp_schema.py` - MCP tool schema list.
- `tools/patch_tools.py` - patch, search, and git commit helpers.
- `tools/desktop_tools.py` - screenshot, clipboard, notification, lock screen,
  and event log helpers.
- `tools/_ctx.py` - shared runtime context injected by the main module.
- `skills/` - optional Codex skills for clients that want task-specific docs.

## Verification

Run before publishing changes:

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
$env:PYTHONDONTWRITEBYTECODE = "1"
.\venv\Scripts\python.exe -c "import windows_remote_executor as m; print(m.SETTINGS.app_name, len(m.MCP_TOOLS))"
```

## Publishing

For public GitHub releases, publish from a fresh sanitized tree. Do not push old
local Git history because previous private paths, logs, and setup scripts may
exist in older commits.
