# -*- coding: utf-8 -*-
"""Shared runtime context for tool modules.

All dependencies are injected by the main module (windows_remote_executor.py)
at startup via setup(). Tool modules import from here to avoid circular imports.
"""

from pathlib import Path
from fastapi import HTTPException

# ========== Runtime-injected dependencies ==========
# Set by main module via setup() before any tool is called.

_run_ps = None           # function(command, timeout) -> dict
_add_audit = None        # function(action, detail, source, client_id, ip) -> None
_detect_encoding = None  # function(path: Path) -> str

# ========== Config constants ==========
# Populated by setup() from main module globals.

LOG_DIR: Path = Path(".")
UPLOAD_DIR: Path = Path(".")
TEMP_DIR: Path = Path(".")
LOG_RETENTION_DAYS: int = 7


def setup(*, run_ps, add_audit, detect_encoding,
          log_dir, upload_dir, temp_dir, log_retention_days):
    """Inject runtime dependencies from main module. Called once at startup."""
    global _run_ps, _add_audit, _detect_encoding
    global LOG_DIR, UPLOAD_DIR, TEMP_DIR, LOG_RETENTION_DAYS

    _run_ps = run_ps
    _add_audit = add_audit
    _detect_encoding = detect_encoding
    LOG_DIR = Path(log_dir)
    UPLOAD_DIR = Path(upload_dir)
    TEMP_DIR = Path(temp_dir)
    LOG_RETENTION_DAYS = log_retention_days
