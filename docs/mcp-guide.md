# MCP Guide

Sky Windows Remote Executor exposes an MCP-compatible HTTP endpoint at:

```text
http://<host>:8765/mcp
```

For local testing, use:

```text
http://localhost:8765/mcp
```

## Minimal JSON-RPC Calls

Initialize:

```powershell
curl -X POST http://localhost:8765/mcp `
  -H "Content-Type: application/json" `
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}'
```

List tools:

```powershell
curl -X POST http://localhost:8765/mcp `
  -H "Content-Type: application/json" `
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}'
```

Run a command:

```powershell
curl -X POST http://localhost:8765/mcp `
  -H "Content-Type: application/json" `
  -d '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"run_command","arguments":{"command":"whoami","shell":"cmd","timeout":10}}}'
```

## Common Tools

- `run_command` - synchronous PowerShell, CMD, or Python command.
- `start_long_task` / `get_task_status` / `get_task_log` - long-running Python scripts.
- `fs_read`, `fs_write`, `fs_list`, `content_search`, `patch_file` - file operations.
- `upload_file`, `download_file`, `batch_download`, `download_folder` - file transfer.
- `screenshot`, `clipboard`, `send_notification`, `get_event_log` - desktop helpers.
- `process_list`, `process_kill`, `service_list`, `reg_read`, `reg_write` - system tools.

Large file responses use short-lived transfer tickets and a separate REST URL
for the actual bytes.
