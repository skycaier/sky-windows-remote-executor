# Contributing

Thanks for helping improve Sky Windows Remote Executor.

## Development

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\venv\Scripts\python.exe -m unittest discover -s tests -v
.\venv\Scripts\python.exe -u windows_remote_executor.py
```

The default development data directory is controlled by `WRE_DATA_DIR`. The
provided `start-dev.bat` uses `.wre-data` in the repository root.

## Pull Requests

- Keep changes focused.
- Add or update tests for behavior changes.
- Do not commit local logs, virtual environments, `.claude/settings.local.json`,
  machine-specific paths, or private network addresses.
- Avoid weakening the localhost-by-default deployment stance.
