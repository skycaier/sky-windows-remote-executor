# CLAUDE.md

Read `AGENTS.md` first.

Short path:

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m unittest discover -s tests -v
.\venv\Scripts\python.exe -u windows_remote_executor.py
```

Default Web UI: `http://localhost:8765`

Default MCP endpoint: `http://localhost:8765/mcp`

Safety rule: keep `WRE_HOST=127.0.0.1` unless the user explicitly asks for a
trusted remote deployment behind a firewall, VPN, SSH tunnel, or reverse proxy.
