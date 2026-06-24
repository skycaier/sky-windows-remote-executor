# CODEX.md

Read `AGENTS.md` first.

Use `windows_remote_executor.py` as the main entry point. The project is a
Windows-hosted FastAPI + MCP remote executor, not an SSH wrapper.

Before declaring work complete:

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
$env:PYTHONDONTWRITEBYTECODE = "1"
.\venv\Scripts\python.exe -c "import windows_remote_executor as m; print(m.SETTINGS.app_name, len(m.MCP_TOOLS))"
```
