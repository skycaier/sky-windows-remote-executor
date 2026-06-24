# -*- coding: utf-8 -*-
# windows_remote_executor.py
# Sky Windows Remote Executor
# New in v3.8 (batch_download + download_folder via zip/transfer_reference): 
#              - 标准 MCP HTTP transport 兼容（initialize / tools/list / tools/call）
#              - 核心 + 管理全覆盖：run_command, fs_*, screenshot, clipboard, system_info
#              - 异步任务全家桶：start_long_task, get_task_status, get_task_log, stop_task, list_tasks, clear_finished_tasks
#              - 服务管理全家桶：service_list, service_start, service_stop, service_restart, get_service_info, set_autostart
#              - 配置与健康：get_config, update_config, cleanup_logs, health_check
#              - 进程/注册表/计划任务/网络/事件/通知/锁屏：process_list, reg_read/write, scheduled_*, net_*, get_event_log, send_notification, lock_screen
#              - 文件下载/批量上传专用工具
#              现在 Hermes 可通过统一 MCP 接口完成原 REST API 几乎 100% 的远程 Windows 操作能力
#              完全兼容原有 REST API 和 Web UI（向后兼容）。
# New in v3.5: 彻底解决 Windows multiprocessing.Pool spawn 导致 executor 崩溃的问题。
#              - 模块顶层 import-safe（副作用移入 if __name__ == "__main__"）
#              - 新增 REMOTE_EXECUTOR_CHILD 环境变量标记
#              - 强制 set_start_method('spawn', force=True)
#              - 顶部增加醒目多进程使用规范说明
#              基于真实 Python multiprocessing 文档（spawn 会 re-execute __main__ top-level code）
# New in v3.4: Fixed /download returning 400 for large files (175MB+ .zip) and complex Windows paths.
#              Changed from GET + query param (?path=...) to POST + JSON body to avoid URL encoding issues with \, :, Chinese chars, long paths.
#              FileResponse still streams large files efficiently (no memory blowup). Added media_type for proper browser download.
# New in v3.3: batch ops, run_sync, file R/W/search, process mgmt,
#              registry, services, scheduled tasks, network tools,
#              clipboard, notification, lock screen, event log
# Based on winremote-mcp (github.com/dddabtc/winremote-mcp) patterns

# ====================== 【重要】WINDOWS MULTIPROCESSING 防护 ======================
# Windows 下 multiprocessing.Pool 使用 'spawn' 启动方法（默认）。
# 子进程会重新 import __main__ 模块并**完整执行顶层代码**。
# 如果用户脚本没有把 multiprocessing 相关代码包在 if __name__ == "__main__": 里面，
# 就会导致 worker 进程重复执行脚本顶层代码（bind port、创建全局资源等），
# 最终可能拖垮 executor 主进程（即使 executor 用 subprocess 隔离了用户脚本）。
#
# 【用户脚本必须严格遵守】：
#   from multiprocessing import Pool
#   def worker(x): return x*x
#   if __name__ == "__main__":   # ← 必须加这句！
#       with Pool(4) as p:
#           print(p.map(worker, range(10)))
#
# 本 executor 已做 import-safe 处理：
#   - 所有目录创建、线程启动等副作用已移入 if __name__ == "__main__": 
#   - /run 时会传递 REMOTE_EXECUTOR_CHILD=1 环境变量（未来可扩展跳过逻辑）
#   - 启动时强制 set_start_method('spawn', force=True)
#
# 参考 Python 官方文档: https://docs.python.org/3/library/multiprocessing.html#the-spawn-start-method
# =============================================================================

import subprocess, uuid, os, sys, shutil, json, asyncio, socket, base64, glob, zipfile
import multiprocessing
from dataclasses import dataclass
from pathlib import Path
from datetime import datetime, timedelta
import threading
import time as _time
from typing import Dict, Optional, List, Any

from fastapi import FastAPI, HTTPException, UploadFile, File, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from pydantic import BaseModel, Field
import uvicorn

# v3.9 Phase 2: Domain tool modules (see tools/__init__.py for architecture)
from tools import _ctx
from tools.patch_tools import patch_file, content_search, git_commit
from tools.desktop_tools import take_screenshot, get_clipboard, set_clipboard, send_notification, lock_screen, get_event_log
from tools.mcp_schema import MCP_TOOLS


APP_VERSION = "3.9"
DEFAULT_SERVICE_NAME = "SkyWindowsRemoteExecutor"


@dataclass(frozen=True)
class Settings:
    app_name: str
    app_version: str
    service_name: str
    host: str
    port: int
    data_dir: Path
    log_dir: Path
    upload_dir: Path
    temp_dir: Path
    log_retention_days: int
    audit_max: int
    autostart_task_name: str


def _default_data_dir(env: dict) -> Path:
    if env.get("WRE_DATA_DIR"):
        return Path(env["WRE_DATA_DIR"]).expanduser()
    if env.get("PROGRAMDATA"):
        return Path(env["PROGRAMDATA"]) / DEFAULT_SERVICE_NAME
    return Path.home() / ".sky-windows-remote-executor"


def _env_int(env: dict, key: str, default: int) -> int:
    raw = env.get(key)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{key} must be an integer, got {raw!r}") from exc


def _env_path(env: dict, key: str, default: Path) -> Path:
    raw = env.get(key)
    return Path(raw).expanduser() if raw else default


def get_settings(env: Optional[dict] = None) -> Settings:
    """Build runtime settings from environment variables.

    Defaults are intentionally localhost-only and user-neutral for safe public
    releases. Set WRE_HOST=0.0.0.0 only behind a trusted firewall or tunnel.
    """
    source = os.environ if env is None else env
    data_dir = _default_data_dir(source)
    service_name = source.get("WRE_SERVICE_NAME") or DEFAULT_SERVICE_NAME
    return Settings(
        app_name=source.get("WRE_APP_NAME") or "Sky Windows Remote Executor",
        app_version=source.get("WRE_APP_VERSION") or APP_VERSION,
        service_name=service_name,
        host=source.get("WRE_HOST") or "127.0.0.1",
        port=_env_int(source, "WRE_PORT", 8765),
        data_dir=data_dir,
        log_dir=_env_path(source, "WRE_LOG_DIR", data_dir / "logs"),
        upload_dir=_env_path(source, "WRE_UPLOAD_DIR", data_dir / "uploads"),
        temp_dir=_env_path(source, "WRE_TEMP_DIR", data_dir / "temp"),
        log_retention_days=_env_int(source, "WRE_LOG_RETENTION_DAYS", 7),
        audit_max=_env_int(source, "WRE_AUDIT_MAX", 500),
        autostart_task_name=source.get("WRE_AUTOSTART_TASK_NAME") or f"{service_name}AutoStart",
    )


SETTINGS = get_settings()

app = FastAPI(title=SETTINGS.app_name, version=SETTINGS.app_version)

tasks: Dict[str, dict] = {}
tasks_lock = threading.Lock()
audit_log: List[dict] = []
audit_lock = threading.Lock()
_audit_id_counter = 0
AUDIT_MAX = SETTINGS.audit_max

LOG_DIR = SETTINGS.log_dir
AUDIT_LOG_FILE = LOG_DIR / "audit.jsonl"
UPLOAD_DIR = SETTINGS.upload_dir
LOG_RETENTION_DAYS = SETTINGS.log_retention_days

TASK_NAME = SETTINGS.autostart_task_name
SERVICE_SCRIPT = Path(__file__).resolve()

ws_clients: Dict[str, set] = {}
ws_global_clients: set = set()
ws_audit_clients: set = set()

# v3.9 P1#7: Per-client working directory memory
_client_cwd: Dict[str, str] = {}
_client_cwd_lock = threading.Lock()

TASK_TTL_SECONDS = 48 * 3600
CLEANUP_INTERVAL = 600

# v3.7: Transfer ticket system for control/data plane separation
TRANSFER_TICKET_TTL = 300            # 5 minutes
TICKET_CLEANUP_INTERVAL = 60         # cleanup expired tickets every 60s
TICKET_FILE_THRESHOLD = 1024 * 1024  # 1MB: files above this use ticket-based transfer
FS_READ_BINARY_THRESHOLD = 1024 * 1024     # 1MB binary threshold for fs_read ticket mode
FS_READ_TEXT_THRESHOLD = 100 * 1024        # 100KB text threshold for fs_read ticket mode
TEMP_DIR = SETTINGS.temp_dir                # temp directory for zip archives
ZIP_ORPHAN_AGE = 300                         # 5 min grace before cleaning orphan zips

_transfer_tickets: Dict[str, dict] = {}
_transfer_tickets_lock = threading.Lock()
_zip_temp_files: Dict[str, dict] = {}       # ticket_id -> {"path": ..., "created_at": ...}
_zip_temp_files_lock = threading.Lock()

# ==================== Pydantic Models ====================

class RunRequest(BaseModel):
    script_path: str
    args: list = []
    cwd: Optional[str] = None
    python_path: Optional[str] = None
    client_id: Optional[str] = Field(None, description="Client identifier")
    client_ip: Optional[str] = Field(None, description="Client IP for task isolation")

class RunSyncRequest(BaseModel):
    script_path: str
    args: list = []
    cwd: Optional[str] = None
    timeout: int = 30
    python_path: Optional[str] = None
    client_id: Optional[str] = Field(None, description="Client identifier")

class PowerShellRequest(BaseModel):
    command: str
    timeout: int = None
    client_id: Optional[str] = Field(None, description="Client identifier")
    client_ip: Optional[str] = Field(None, description="Client IP for task isolation")

class FileListRequest(BaseModel):
    path: str
    pattern: str = "*"
    recursive: bool = False
    max_items: int = 5000
    client_id: Optional[str] = Field(None, description="Client identifier")

class FileReadRequest(BaseModel):
    path: str
    encoding: str = "utf-8"
    offset: int = 0
    limit: int = 0
    include_line_numbers: bool = False
    client_id: Optional[str] = Field(None, description="Client identifier")

class FileWriteRequest(BaseModel):
    path: str
    content: str
    encoding: str = "utf-8"
    append: bool = False
    start_line: int = 0
    end_line: int = 0
    backup: bool = True
    insert: bool = False          # True = 插入模式，False = 替换模式（默认）
    parse_escapes: bool = False   # True = 将 \\n \\r \\t 字面字符转为真实换行/回车/制表符
    client_id: Optional[str] = Field(None, description="Client identifier")

class FileSearchRequest(BaseModel):
    pattern: str
    path: str = "."
    recursive: bool = True
    limit: int = 50
    client_id: Optional[str] = Field(None, description="Client identifier")

# v3.4 新增：DownloadRequest 用于 POST /download，避免 GET query 参数中 Windows 路径特殊字符导致 400
class DownloadRequest(BaseModel):
    path: str
    client_id: Optional[str] = Field(None, description="Client identifier")

class ConfigUpdate(BaseModel):
    log_dir: Optional[str] = None
    log_retention_days: Optional[int] = None
    client_id: Optional[str] = Field(None, description="Client identifier")

class ProcessListRequest(BaseModel):
    filter: str = ""
    sort_by: str = "memory"
    limit: int = 30
    client_id: Optional[str] = Field(None, description="Client identifier")

class KillProcessRequest(BaseModel):
    pid: int = 0
    name: str = ""
    client_id: Optional[str] = Field(None, description="Client identifier")

class RegReadRequest(BaseModel):
    key: str
    value_name: str
    client_id: Optional[str] = Field(None, description="Client identifier")

class RegWriteRequest(BaseModel):
    key: str
    value_name: str
    data: str
    reg_type: str = "REG_SZ"
    client_id: Optional[str] = Field(None, description="Client identifier")

class ServiceActionRequest(BaseModel):
    name: str
    client_id: Optional[str] = Field(None, description="Client identifier")

class ServiceListRequest(BaseModel):
    filter: str = ""
    client_id: Optional[str] = Field(None, description="Client identifier")

class TaskScheduleRequest(BaseModel):
    name: str
    command: str
    schedule: str
    client_id: Optional[str] = Field(None, description="Client identifier")

class TaskDeleteRequest(BaseModel):
    name: str
    client_id: Optional[str] = Field(None, description="Client identifier")

class TaskListRequest(BaseModel):
    filter: str = ""
    client_id: Optional[str] = Field(None, description="Client identifier")

class ScrapeRequest(BaseModel):
    url: str
    client_id: Optional[str] = Field(None, description="Client identifier")

class PingRequest(BaseModel):
    host: str
    count: int = 4
    client_id: Optional[str] = Field(None, description="Client identifier")

class PortCheckRequest(BaseModel):
    host: str
    port: int
    timeout: float = 5.0
    client_id: Optional[str] = Field(None, description="Client identifier")

class NetConnectionsRequest(BaseModel):
    filter: str = ""
    limit: int = 50
    client_id: Optional[str] = Field(None, description="Client identifier")

class SetClipboardRequest(BaseModel):
    text: str
    client_id: Optional[str] = Field(None, description="Client identifier")

class NotificationRequest(BaseModel):
    title: str = SETTINGS.app_name
    message: str = ""
    client_id: Optional[str] = Field(None, description="Client identifier")

class EventLogRequest(BaseModel):
    log_name: str = "System"
    count: int = 20
    level: str = ""
    client_id: Optional[str] = Field(None, description="Client identifier")


# v3.7: Transfer ticket request model
class TransferUploadRequest(BaseModel):
    target_path: str
    file_size: int = 0
    filename: str = ""
    client_id: Optional[str] = Field(None, description="Client identifier")


# ==================== Hermes MCP Support (v3.6 新增) ====================
class MCPRequest(BaseModel):
    """兼容 Hermes / Claude MCP HTTP transport 的请求格式
    支持两种常见格式：
    1. 简单格式: {"method": "xxx", "params": {...}}
    2. 标准 JSON-RPC / MCP 格式: {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "...", "arguments": {...}}}
    """
    method: Optional[str] = None
    params: Optional[dict] = None
    jsonrpc: Optional[str] = None
    id: Optional[Any] = None
    # 标准 MCP tools/call 格式
    name: Optional[str] = None
    arguments: Optional[dict] = None
    client_id: Optional[str] = Field(None, description="Client identifier")

    class Config:
        extra = "allow"  # 允许额外字段，最大兼容性


# ==================== Core Helpers ====================

def _broadcast(ws_set: set, message: dict):
    if not ws_set:
        return
    data = json.dumps(message, ensure_ascii=False)
    dead = set()
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    for ws in ws_set:
        try:
            loop.call_soon_threadsafe(asyncio.ensure_future, ws.send_text(data))
        except Exception:
            dead.add(ws)
    ws_set -= dead


def _broadcast_task_update(task_id: str, extra: dict = None):
    payload = {"type": "task_update", "task_id": task_id, "data": tasks.get(task_id, {})}
    if extra:
        payload.update(extra)
    _broadcast(ws_global_clients, payload)
    if task_id in ws_clients:
        _broadcast(ws_clients[task_id], payload)


def _add_audit(action: str, detail: str, source: str = "API", client_id: str = None, ip: str = None):
    global _audit_id_counter
    with audit_lock:
        _audit_id_counter += 1
        entry = {
            "id": _audit_id_counter,
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "action": action,
            "detail": detail[:200],
            "source": source,
        }
        if ip:
            entry["ip"] = ip
        if client_id:
            entry["client_id"] = client_id
        audit_log.append(entry)
        # Persist to JSONL file
        try:
            with open(AUDIT_LOG_FILE, "a", encoding="utf-8") as _jf:
                _jf.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass
        if len(audit_log) > AUDIT_MAX:
            audit_log.pop(0)
    _broadcast(ws_audit_clients, {"type": "audit", "data": entry})


def _get_client_ip(request: Request) -> str:
    """Extract real client IP, checking proxy headers first."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else "unknown"


def _check_task_access(task_id: str, caller_ip: str):
    """Verify task exists and belongs to caller_ip. Raises HTTPException(404) if not.

    Tasks without client_ip (pre-isolation) are visible to all callers (backward compat).
    """
    with tasks_lock:
        if task_id not in tasks:
            raise HTTPException(status_code=404, detail="Task not found")
        task_ip = tasks[task_id].get("client_ip")
        if task_ip is not None and task_ip != caller_ip:
            raise HTTPException(status_code=404, detail="Task not found")


def _filter_tasks_by_ip(tasks_dict: dict, caller_ip: str) -> dict:
    """Return only tasks matching caller_ip. Tasks without client_ip are visible to all."""
    return {
        tid: t for tid, t in tasks_dict.items()
        if t.get("client_ip") is None or t.get("client_ip") == caller_ip
    }


def _run_ps(command: str, timeout: int = None) -> dict:
    """Run a PowerShell command synchronously, return stdout+stderr. timeout=None means no limit."""
    proc = None
    try:
        # Force UTF-8 output encoding to prevent Chinese garbled text on CJK Windows.
        # Without this, PowerShell encodes stdout to the console's OEM code page (e.g. CP936/GBK)
        # while Python decodes as UTF-8, producing mojibake.
        full_command = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; " + command
        proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-Command", full_command],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        stdout, stderr = proc.communicate(timeout=timeout)
        stdout_text = stdout.decode("utf-8", errors="replace").strip()
        stderr_text = stderr.decode("utf-8", errors="replace").strip()
        return {
            "stdout": stdout_text,
            "stderr": stderr_text,
            "returncode": proc.returncode
        }
    except subprocess.TimeoutExpired:
        if proc is not None:
            proc.kill()
            proc.communicate()
        return {"stdout": "", "stderr": "Command timed out", "returncode": -1}
    except Exception as e:
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.communicate()
        return {"stdout": "", "stderr": str(e), "returncode": -1}


def _cleanup_expired_tasks():
    now = _time.time()
    expired = []
    with tasks_lock:
        for tid, t in list(tasks.items()):
            # 跳过仍在运行的任务，避免孤儿进程
            if t.get("status") in ("running", "starting"):
                continue
            end = t.get("end_time")
            start = t.get("start_time")
            ts = 0
            if end:
                try:
                    ts = datetime.fromisoformat(end).timestamp()
                except Exception:
                    ts = 0
            elif start:
                try:
                    ts = datetime.fromisoformat(start).timestamp()
                except Exception:
                    ts = 0
            if ts > 0 and (now - ts) > TASK_TTL_SECONDS:
                expired.append(tid)
        for tid in expired:
            tasks.pop(tid, None)
    if expired:
        _broadcast(ws_global_clients, {"type": "tasks_cleared", "count": len(expired)})


def _cleanup_old_logs():
    if LOG_RETENTION_DAYS <= 0:
        return
    cutoff_ts = (datetime.now() - timedelta(days=LOG_RETENTION_DAYS)).timestamp()
    removed = 0
    try:
        for f in LOG_DIR.glob("*.log"):
            if f.is_file() and f.stat().st_mtime < cutoff_ts:
                f.unlink()
                removed += 1
    except Exception:
        pass
    if removed:
        _add_audit("日志清理", f"已清理 {removed} 个超过 {LOG_RETENTION_DAYS} 天的日志文件", "系统")


# ==================== Transfer Ticket Helpers (v3.7) ====================

def _create_transfer_ticket(ticket_type: str, path: str, file_size: int = 0,
                            file_name: str = "", client_id: str = None) -> dict:
    """Create a short-lived transfer ticket for control/data plane separation."""
    ticket_id = uuid.uuid4().hex
    ticket = {
        "id": ticket_id,
        "type": ticket_type,  # "download" or "upload"
        "path": path,
        "file_size": file_size,
        "file_name": file_name or os.path.basename(path),
        "client_id": client_id,
        "created_at": datetime.now().isoformat(),
        "expires_at": _time.time() + TRANSFER_TICKET_TTL,
        "used": False,
    }
    with _transfer_tickets_lock:
        _transfer_tickets[ticket_id] = ticket
    return ticket


def _validate_and_use_transfer_ticket(ticket_id: str, expected_type: str) -> dict:
    """Atomically validate and consume a transfer ticket.

    Returns the ticket dict. Raises HTTPException on failure.
    """
    with _transfer_tickets_lock:
        ticket = _transfer_tickets.get(ticket_id)
        if ticket is None:
            raise HTTPException(status_code=404, detail=f"Ticket not found: {ticket_id}")
        if ticket["used"]:
            raise HTTPException(status_code=410, detail="Ticket already used")
        if _time.time() > ticket["expires_at"]:
            raise HTTPException(status_code=410, detail="Ticket expired")
        if ticket["type"] != expected_type:
            raise HTTPException(
                status_code=400,
                detail=f"Ticket type mismatch: expected {expected_type}, got {ticket['type']}"
            )
        ticket["used"] = True
        del _transfer_tickets[ticket_id]
        return ticket


def _cleanup_expired_tickets():
    """Remove all expired transfer tickets and their associated temp zip files."""
    now = _time.time()
    with _transfer_tickets_lock:
        expired = [tid for tid, t in _transfer_tickets.items() if now > t["expires_at"]]
        for tid in expired:
            del _transfer_tickets[tid]
    # Clean up zip files associated with expired tickets
    with _zip_temp_files_lock:
        for tid in expired:
            info = _zip_temp_files.pop(tid, None)
            if info:
                try:
                    os.unlink(info["path"])
                except Exception:
                    pass


def _cleanup_orphaned_zips():
    """Remove zip files in TEMP_DIR that are no longer referenced by any active ticket."""
    now = _time.time()
    with _zip_temp_files_lock:
        active_paths = {info["path"] for info in _zip_temp_files.values()}
    try:
        TEMP_DIR.mkdir(parents=True, exist_ok=True)
        for pattern in ("batch_*.zip", "folder_*.zip"):
            for f in TEMP_DIR.glob(pattern):
                if str(f) not in active_paths:
                    age = now - f.stat().st_mtime
                    if age > ZIP_ORPHAN_AGE:
                        try:
                            f.unlink()
                        except Exception:
                            pass
    except Exception:
        pass


def _start_ticket_cleanup_thread():
    """Start a daemon thread that periodically cleans up expired tickets and orphaned zips."""
    def loop():
        while True:
            _time.sleep(TICKET_CLEANUP_INTERVAL)
            try:
                _cleanup_expired_tickets()
            except Exception:
                pass
            try:
                _cleanup_orphaned_zips()
            except Exception:
                pass
    t = threading.Thread(target=loop, daemon=True)
    t.start()


def _register_zip_for_cleanup(ticket_id: str, zip_path: str):
    """Associate a temp zip file with a ticket so cleanup can remove it later."""
    with _zip_temp_files_lock:
        _zip_temp_files[ticket_id] = {"path": zip_path, "created_at": _time.time()}


def _common_ancestor(paths: List[str]) -> Optional[str]:
    """Find the longest common directory prefix among a list of file paths."""
    if not paths:
        return None
    parts_list = [os.path.normpath(p).split(os.sep) for p in paths]
    common = []
    for components in zip(*parts_list):
        if all(c == components[0] for c in components):
            common.append(components[0])
        else:
            break
    if not common:
        return None
    result = os.sep.join(common)
    # If result is just a drive letter like "D:", treat as no common ancestor
    if len(common) == 1 and common[0].endswith(":"):
        return None
    return result


def _create_zip_from_paths(file_paths: List[str]) -> dict:
    """Create a zip archive from a list of file paths.

    Returns:
        dict with keys: zip_path (str|None), file_count (int), total_bytes (int), errors (list)
    """
    zip_name = f"batch_{uuid.uuid4().hex[:12]}.zip"
    zip_path = TEMP_DIR / zip_name
    TEMP_DIR.mkdir(parents=True, exist_ok=True)

    common_root = _common_ancestor(file_paths)
    file_count = 0
    total_bytes = 0
    errors = []
    used_arcnames: set = set()

    try:
        compression = zipfile.ZIP_DEFLATED
    except RuntimeError:
        compression = zipfile.ZIP_STORED

    try:
        with zipfile.ZipFile(str(zip_path), 'w', compression) as zf:
            for fp in file_paths:
                try:
                    if not os.path.exists(fp):
                        errors.append({"path": fp, "error": "File not found"})
                        continue
                    if os.path.isdir(fp):
                        errors.append({"path": fp, "error": "Is a directory, skipped"})
                        continue

                    file_size = os.path.getsize(fp)
                    # Compute arcname
                    if common_root:
                        arcname = os.path.relpath(fp, common_root)
                    else:
                        arcname = os.path.basename(fp)

                    # Deduplicate arcnames
                    base_arcname = arcname
                    counter = 1
                    while arcname in used_arcnames:
                        name, ext = os.path.splitext(base_arcname)
                        arcname = f"{name}_{counter}{ext}"
                        counter += 1
                    used_arcnames.add(arcname)

                    zf.write(fp, arcname)
                    file_count += 1
                    total_bytes += file_size
                except PermissionError:
                    errors.append({"path": fp, "error": "Permission denied"})
                except Exception as e:
                    errors.append({"path": fp, "error": str(e)})
    except Exception as e:
        # If zip creation itself fails, clean up and return error
        try:
            os.unlink(str(zip_path))
        except Exception:
            pass
        return {"zip_path": None, "file_count": 0, "total_bytes": 0,
                "errors": [{"path": "", "error": f"Failed to create zip: {e}"}]}

    if file_count == 0:
        try:
            os.unlink(str(zip_path))
        except Exception:
            pass
        return {"zip_path": None, "file_count": 0, "total_bytes": 0,
                "errors": errors + [{"path": "", "error": "No valid files to pack"}]}

    return {"zip_path": str(zip_path), "file_count": file_count,
            "total_bytes": total_bytes, "errors": errors}


def _create_zip_from_folder(folder_path: str, pattern: str = "*", recursive: bool = True) -> dict:
    """Create a zip archive from a folder's contents matching a pattern.

    Returns:
        dict with keys: zip_path (str|None), file_count (int), total_bytes (int), errors (list)
    """
    folder = Path(folder_path)
    if not folder.exists():
        return {"zip_path": None, "file_count": 0, "total_bytes": 0,
                "errors": [{"path": folder_path, "error": "Folder not found"}]}
    if not folder.is_dir():
        return {"zip_path": None, "file_count": 0, "total_bytes": 0,
                "errors": [{"path": folder_path, "error": "Not a directory"}]}

    folder_name = folder.name or folder.parent.name or "download"
    zip_name = f"folder_{folder_name}_{uuid.uuid4().hex[:12]}.zip"
    zip_path = TEMP_DIR / zip_name
    TEMP_DIR.mkdir(parents=True, exist_ok=True)

    # Root is parent of folder so arcnames include folder name (e.g. "src/main.py")
    root = folder.parent

    file_count = 0
    total_bytes = 0
    errors = []

    try:
        compression = zipfile.ZIP_DEFLATED
    except RuntimeError:
        compression = zipfile.ZIP_STORED

    try:
        with zipfile.ZipFile(str(zip_path), 'w', compression) as zf:
            if recursive:
                items = list(folder.rglob(pattern))
            else:
                items = list(folder.glob(pattern))

            for item in items:
                try:
                    if item.is_dir():
                        continue
                    if not item.exists():
                        continue
                    fp = str(item)
                    file_size = item.stat().st_size
                    arcname = str(item.relative_to(root))
                    zf.write(fp, arcname)
                    file_count += 1
                    total_bytes += file_size
                except PermissionError:
                    errors.append({"path": str(item), "error": "Permission denied"})
                except Exception as e:
                    errors.append({"path": str(item), "error": str(e)})
    except Exception as e:
        try:
            os.unlink(str(zip_path))
        except Exception:
            pass
        return {"zip_path": None, "file_count": 0, "total_bytes": 0,
                "errors": [{"path": folder_path, "error": f"Failed to create zip: {e}"}]}

    if file_count == 0:
        try:
            os.unlink(str(zip_path))
        except Exception:
            pass
        return {"zip_path": None, "file_count": 0, "total_bytes": 0,
                "errors": errors + [{"path": folder_path, "error": "No matching files found in folder"}]}

    return {"zip_path": str(zip_path), "file_count": file_count,
            "total_bytes": total_bytes, "errors": errors}


def _start_cleanup_thread():
    def loop():
        while True:
            _time.sleep(CLEANUP_INTERVAL)
            try:
                _cleanup_expired_tasks()
            except Exception:
                pass
            try:
                _cleanup_old_logs()
            except Exception:
                pass
    t = threading.Thread(target=loop, daemon=True)
    t.start()


def _detect_encoding(path: Path) -> str:
    """自动检测文件编码 (v3.9 改进 P1#6)
    优先尝试 chardet（如果已安装 pip install chardet），否则回退 UTF-8 → GBK 探测。
    Windows 上很多 .ini / .txt / .py 历史文件是 GBK/GB2312，自动检测可避免乱码。
    """
    try:
        with open(path, "rb") as f:
            raw = f.read(8192)
        # 优先 chardet（高准确率）
        try:
            import chardet
            det = chardet.detect(raw)
            if det and det.get("encoding"):
                enc = det["encoding"].lower()
                if enc in ("gb2312", "gbk", "gb18030"):
                    return "gbk"
                if enc == "utf-8":
                    return "utf-8"
                # 其他编码尝试用它
                try:
                    raw.decode(enc)
                    return enc
                except:
                    pass
        except ImportError:
            pass  # chardet 未安装则跳过

        # 回退探测
        try:
            raw.decode("utf-8")
            return "utf-8"
        except UnicodeDecodeError:
            pass
        try:
            raw.decode("gbk")
            return "gbk"
        except UnicodeDecodeError:
            pass
        return "utf-8"
    except Exception:
        return "utf-8"


# take_screenshot, patch_file, content_search, git_commit → imported from tools/* modules
# (v3.9 Phase 2 architecture — see tools/__init__.py)


# ==================== v3.9 P2#8: fs_diff 工具 ====================

def fs_diff(path: str, client_id: str = None) -> dict:
    """Return unified diff for a path (file or git repo).

    - If the path is inside a git repo: returns `git diff` output.
    - If a .bak backup exists alongside the file: returns diff against .bak.
    - Otherwise: returns a message indicating no diff is available.
    """
    p = Path(path).resolve()
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"Path not found: {path}")

    # Strategy 1: Git diff (check if path or its parent is in a git repo)
    git_root = None
    scan = p if p.is_dir() else p.parent
    while scan != scan.parent:
        if (scan / ".git").exists():
            git_root = scan
            break
        scan = scan.parent

    if git_root:
        try:
            import subprocess as _sp
            cmd = ["git", "-C", str(git_root), "diff"]
            # If path is a file, diff just that file
            if p.is_file():
                cmd.append(str(p.relative_to(git_root)))
            proc = _sp.run(cmd, capture_output=True, text=True, timeout=30,
                           creationflags=subprocess.CREATE_NO_WINDOW)
            diff_text = proc.stdout.strip()
            _add_audit("GitDiff", f"{path} (git)", "MCP", client_id=client_id)
            if not diff_text:
                return {"diff": "", "message": "Working tree clean (no changes)", "path": str(p),
                        "git_root": str(git_root), "method": "git"}
            return {"diff": diff_text[:8000], "path": str(p), "git_root": str(git_root),
                    "method": "git", "message": f"git diff ({len(diff_text)} chars)"}
        except Exception as e:
            # git failed, fall through to file-level diff
            pass

    # Strategy 2: File diff against .bak backup
    if p.is_file():
        bak = Path(str(p) + ".bak")
        if bak.exists():
            try:
                import difflib
                old = bak.read_text(encoding="utf-8", errors="replace")
                new = p.read_text(encoding="utf-8", errors="replace")
                diff = "\n".join(difflib.unified_diff(
                    old.splitlines(keepends=True),
                    new.splitlines(keepends=True),
                    fromfile=f"{p.name}.bak", tofile=p.name, lineterm=""
                ))
                _add_audit("文件Diff", f"{path} vs .bak", "MCP", client_id=client_id)
                if not diff:
                    return {"diff": "", "message": "File unchanged from .bak", "path": str(p),
                            "method": "backup"}
                return {"diff": diff[:8000], "path": str(p), "method": "backup",
                        "message": f"diff vs .bak ({len(diff)} chars)"}
            except Exception as e:
                return {"diff": "", "error": f"Failed reading .bak: {e}", "path": str(p)}

    # Fallback
    return {"diff": "", "message": "无法生成 diff：路径不在 git 仓库中，且没有 .bak 备份文件",
            "path": str(p), "hint": "可使用 git repo 或先通过 fs_write(backup=true) 创建 .bak 备份"}


# ==================== Config ====================

@app.get("/config")
def get_config():
    return {"log_dir": str(LOG_DIR), "log_retention_days": LOG_RETENTION_DAYS, "upload_dir": str(UPLOAD_DIR)}

@app.post("/config")
def update_config(req: ConfigUpdate):
    global LOG_DIR, LOG_RETENTION_DAYS
    changed = []
    if req.log_dir is not None:
        new_path = Path(req.log_dir)
        try:
            new_path.mkdir(parents=True, exist_ok=True)
            LOG_DIR = new_path
            changed.append(f"log_dir -> {LOG_DIR}")
            _add_audit("修改配置", f"日志目录 -> {LOG_DIR}", "UI", client_id=getattr(req, 'client_id', None))
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Cannot create dir: {e}")
    if req.log_retention_days is not None:
        if req.log_retention_days < 0:
            raise HTTPException(status_code=400, detail="Days cannot be negative")
        LOG_RETENTION_DAYS = req.log_retention_days
        changed.append(f"retention -> {LOG_RETENTION_DAYS}d")
        _add_audit("修改配置", f"日志保留天数 -> {LOG_RETENTION_DAYS}", "UI", client_id=getattr(req, 'client_id', None))
    return {"message": "Config updated", "changed": changed}

@app.post("/config/cleanup-now")
def manual_cleanup():
    _cleanup_old_logs()
    return {"message": "Cleanup executed", "retention_days": LOG_RETENTION_DAYS}


# ==================== Task Execution ====================

def _run_script_internal(req: RunRequest, notify_on_complete: bool = False):
    """Create and start a script task. IP isolation: uses req.client_ip for the task."""
    if not os.path.exists(req.script_path):
        raise HTTPException(status_code=400, detail=f"Script not found: {req.script_path}")
    task_id = str(uuid.uuid4())[:8]
    log_file = LOG_DIR / f"{task_id}.log"

    def _execute():
        try:
            cwd = req.cwd or str(Path(req.script_path).parent)
            with open(log_file, "wb", buffering=0) as f:
                # 【v3.5 修改】添加 REMOTE_EXECUTOR_CHILD 标记，子进程可检测此环境变量（便于未来扩展防护逻辑）
                env = {**os.environ, "PYTHONIOENCODING": "utf-8", "REMOTE_EXECUTOR_CHILD": "1"}
                py = req.python_path or "python"
                process = subprocess.Popen(
                    [py, "-u", req.script_path] + req.args,
                    stdout=f, stderr=subprocess.STDOUT, cwd=cwd, env=env,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
                with tasks_lock:
                    if task_id in tasks:
                        tasks[task_id].update({"pid": process.pid, "status": "running"})
                _broadcast_task_update(task_id)
                process.wait()
                with tasks_lock:
                    if task_id in tasks:
                        tasks[task_id].update({"status": "finished", "return_code": process.returncode, "end_time": datetime.now().isoformat()})
                _broadcast_task_update(task_id)
                # v3.9 P1#5: notify on task completion
                if notify_on_complete:
                    _broadcast_task_update(task_id, {
                        "type": "task_completed", "notify": True,
                        "message": f"Task {task_id} finished (return_code={process.returncode})"
                    })
        except Exception as e:
            with tasks_lock:
                if task_id in tasks:
                    tasks[task_id].update({"status": "error", "error": str(e), "end_time": datetime.now().isoformat()})
            _broadcast_task_update(task_id)
            # v3.9 P1#5: notify on task failure
            if notify_on_complete:
                _broadcast_task_update(task_id, {
                    "type": "task_completed", "notify": True,
                    "message": f"Task {task_id} failed: {str(e)[:100]}"
                })

    with tasks_lock:
        tasks[task_id] = {"status": "starting", "start_time": datetime.now().isoformat(), "log_file": str(log_file), "script": req.script_path, "python_path": req.python_path or "python", "pid": None, "return_code": None, "error": None, "end_time": None, "client_id": req.client_id, "client_ip": req.client_ip}
    _broadcast_task_update(task_id)
    threading.Thread(target=_execute, daemon=True).start()
    py_info = f" | python: {req.python_path}" if req.python_path else ""
    _add_audit("运行脚本", f"{req.script_path} (task: {task_id}){py_info}", "API", client_id=getattr(req, 'client_id', None))
    return {"task_id": task_id, "status": "started", "log_file": str(log_file)}


@app.post("/run")
def run_script(req: RunRequest, notify_on_complete: bool = False, request: Request = None):
    """Run a Python script asynchronously. IP-isolated: caller's IP is stored in the task."""
    # IP isolation: extract caller IP and store in the task
    if request is not None:
        req.client_ip = req.client_ip or _get_client_ip(request)
    return _run_script_internal(req, notify_on_complete=notify_on_complete)


@app.post("/run-sync")
def run_script_sync(req: RunSyncRequest):
    """Run a script synchronously and return output directly. For short tasks only."""
    if not os.path.exists(req.script_path):
        raise HTTPException(status_code=400, detail=f"Script not found: {req.script_path}")
    proc = None
    try:
        cwd = req.cwd or str(Path(req.script_path).parent)
        # 【v3.5 修改】添加 REMOTE_EXECUTOR_CHILD 标记
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "REMOTE_EXECUTOR_CHILD": "1"}
        py = req.python_path or "python"
        proc = subprocess.Popen(
            [py, "-u", req.script_path] + req.args,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=cwd, env=env, creationflags=subprocess.CREATE_NO_WINDOW
        )
        stdout, stderr = proc.communicate(timeout=req.timeout)
        py_info = f" | python: {req.python_path}" if req.python_path else ""
        _add_audit("同步运行", f"{req.script_path}{py_info}", "API", client_id=getattr(req, 'client_id', None))
        return {
            "stdout": stdout.decode("utf-8", errors="replace"),
            "stderr": stderr.decode("utf-8", errors="replace"),
            "returncode": proc.returncode
        }
    except subprocess.TimeoutExpired:
        if proc is not None:
            proc.kill()
            proc.communicate()
        return {"stdout": "", "stderr": f"Timed out after {req.timeout}s", "returncode": -1}
    except Exception as e:
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.communicate()
        return {"stdout": "", "stderr": str(e), "returncode": -1}


def _stop_task_internal(task_id: str, caller_ip: str):
    """Stop a running task. Only allows stopping tasks belonging to caller_ip."""
    _check_task_access(task_id, caller_ip)
    with tasks_lock:
        task = tasks[task_id]
        if task["status"] != "running" or task["pid"] is None:
            return {"message": "Task is not running", "task_id": task_id}
        pid = task["pid"]
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
        with tasks_lock:
            if task_id in tasks:
                task.update({"status": "stopped", "end_time": datetime.now().isoformat()})
        _broadcast_task_update(task_id)
        _add_audit("停止任务", f"task: {task_id}, PID: {pid}", "UI")
        return {"message": "Task stopped", "task_id": task_id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed: {e}")


@app.post("/stop/{task_id}")
def stop_task(task_id: str):
    """Stop a running task. Web UI only — bypasses IP isolation."""
    with tasks_lock:
        if task_id not in tasks:
            raise HTTPException(status_code=404, detail="Task not found")
        task = tasks[task_id]
        if task["status"] != "running" or task["pid"] is None:
            return {"message": "Task is not running", "task_id": task_id}
        pid = task["pid"]
    try:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, timeout=10)
        with tasks_lock:
            tasks[task_id]["status"] = "stopped"
            tasks[task_id]["end_time"] = datetime.now().isoformat()
        _broadcast_task_update(task_id)
        return {"message": "Task stopped", "task_id": task_id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed: {e}")


def _get_status_internal(task_id: str, caller_ip: str):
    """Get task status. Only allows accessing tasks belonging to caller_ip."""
    _check_task_access(task_id, caller_ip)
    with tasks_lock:
        return dict(tasks[task_id])


@app.get("/status/{task_id}")
def get_status(task_id: str):
    """Get task status. Web UI only — bypasses IP isolation."""
    with tasks_lock:
        if task_id not in tasks:
            raise HTTPException(status_code=404, detail="Task not found")
        return dict(tasks[task_id])

def _get_log_internal(task_id: str, max_lines: int, caller_ip: str):
    """Get task log. Only allows accessing tasks belonging to caller_ip."""
    _check_task_access(task_id, caller_ip)
    with tasks_lock:
        log_file = tasks[task_id]["log_file"]
    if not os.path.exists(log_file):
        return {"log": "", "message": "Log file not created yet"}
    try:
        with open(log_file, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except Exception as e:
        return {"log": "", "error": str(e)}
    return {"log": "".join(lines[-max_lines:]), "total_lines": len(lines)}


@app.get("/log/{task_id}")
def get_log(task_id: str, max_lines: int = 200):
    """Get task log. Web UI only — bypasses IP isolation."""
    # Verify task exists, then serve log regardless of IP
    with tasks_lock:
        if task_id not in tasks:
            raise HTTPException(status_code=404, detail="Task not found")
        log_file = tasks[task_id]["log_file"]
    if not os.path.exists(log_file):
        return {"log": "", "message": "Log file not created yet"}
    try:
        with open(log_file, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except Exception as e:
        return {"log": "", "error": str(e)}
    return {"log": "".join(lines[-max_lines:]), "total_lines": len(lines)}

def _list_tasks_internal(caller_ip: str):
    """List tasks filtered by caller_ip. Tasks without client_ip are visible to all (backward compat)."""
    with tasks_lock:
        return _filter_tasks_by_ip(tasks, caller_ip)


@app.get("/tasks")
def list_tasks():
    """List all tasks. Web UI only — bypasses IP isolation, shows all tasks."""
    with tasks_lock:
        return dict(tasks)


def _clear_finished_internal(caller_ip: str):
    """Clear finished/error/stopped tasks belonging to caller_ip only."""
    removed = []
    with tasks_lock:
        for tid in list(tasks.keys()):
            if tasks[tid]["status"] in ("finished", "error", "stopped", "timeout"):
                task_ip = tasks[tid].get("client_ip")
                # Only clear tasks matching caller_ip (or tasks without IP for backward compat)
                if task_ip is None or task_ip == caller_ip:
                    tasks.pop(tid, None)
                    removed.append(tid)
    return {"message": f"cleared {len(removed)} tasks", "removed": removed}


@app.post("/tasks/clear-finished")
def clear_finished_tasks():
    """Clear all finished tasks. Web UI only — bypasses IP isolation."""
    removed = []
    with tasks_lock:
        for tid in list(tasks.keys()):
            if tasks[tid]["status"] in ("finished", "error", "stopped", "timeout"):
                tasks.pop(tid, None)
                removed.append(tid)
    return {"message": f"cleared {len(removed)} tasks", "removed": removed}


def _run_powershell_internal(req: PowerShellRequest):
    """Create and start a PowerShell task. IP isolation: uses req.client_ip for the task."""
    task_id = str(uuid.uuid4())[:8]
    log_file = LOG_DIR / f"ps_{task_id}.log"

    def _execute():
        try:
            with open(log_file, "wb", buffering=0) as f:
                process = subprocess.Popen(["powershell", "-Command", req.command], stdout=f, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
                with tasks_lock:
                    if task_id in tasks:
                        tasks[task_id].update({"pid": process.pid, "status": "running"})
                _broadcast_task_update(task_id)
                try:
                    process.wait(timeout=req.timeout)
                    with tasks_lock:
                        if task_id in tasks:
                            tasks[task_id].update({"status": "finished", "return_code": process.returncode, "end_time": datetime.now().isoformat()})
                except subprocess.TimeoutExpired:
                    process.kill()
                    with tasks_lock:
                        if task_id in tasks:
                            tasks[task_id].update({"status": "timeout", "end_time": datetime.now().isoformat()})
                _broadcast_task_update(task_id)
        except Exception as e:
            with tasks_lock:
                if task_id in tasks:
                    tasks[task_id].update({"status": "error", "error": str(e), "end_time": datetime.now().isoformat()})
            _broadcast_task_update(task_id)

    with tasks_lock:
        tasks[task_id] = {"status": "starting", "start_time": datetime.now().isoformat(), "log_file": str(log_file), "script": f"PS: {req.command[:80]}", "pid": None, "return_code": None, "error": None, "end_time": None, "type": "powershell", "client_id": req.client_id, "client_ip": req.client_ip}
    _broadcast_task_update(task_id)
    threading.Thread(target=_execute, daemon=True).start()
    _add_audit("执行PS命令", f"{req.command[:100]} (task: {task_id})", "API", client_id=getattr(req, 'client_id', None))
    return {"task_id": task_id, "status": "started", "log_file": str(log_file)}


@app.post("/powershell")
def run_powershell(req: PowerShellRequest, request: Request):
    """Run a PowerShell command asynchronously. IP-isolated: caller's IP is stored in the task."""
    # IP isolation: extract caller IP and store in the task
    req.client_ip = req.client_ip or _get_client_ip(request)
    return _run_powershell_internal(req)


@app.post("/powershell-sync")
def run_powershell_sync(req: PowerShellRequest):
    """Run PowerShell command synchronously, return output directly."""
    result = _run_ps(req.command, req.timeout)
    _add_audit("执行PS(同步)", f"{req.command[:100]}", "API", client_id=getattr(req, 'client_id', None))
    return result


# ==================== File Operations ====================

def _check_upload_guard(content_prefix: bytes, target_path: str):
    """Reject uploads whose content looks like an API error response.

    Protects against accidentally saving HTTP error bodies as source code.
    """
    suffix = Path(target_path).suffix
    if suffix in (".py", ".ps1", ".bat", ".cmd", ".sh", ".js", ".ts", ".go", ".rs", ".c", ".cpp", ".h", ".java", ".rb", ".php"):
        try:
            text_snip = content_prefix.decode("utf-8", errors="ignore").strip()
        except Exception:
            text_snip = ""
        if text_snip.startswith('{"detail":') or text_snip.startswith('{"error":') or text_snip in ("File not found", "Not found", "Internal Server Error"):
            raise HTTPException(
                status_code=422,
                detail=f"Refusing to upload apparent API error response to {suffix} file: {text_snip[:100]}. "
                       "The content looks like an HTTP error body, not valid source code."
            )


@app.post("/upload")
def upload_file(file: UploadFile = File(...), target_path: Optional[str] = None):
    if target_path is None:
        target_path = str(UPLOAD_DIR / file.filename)
    try:
        first_chunk = file.file.read(256)
        _check_upload_guard(first_chunk, target_path)
        with open(target_path, "wb") as f:
            f.write(first_chunk)
            shutil.copyfileobj(file.file, f)
        _add_audit("上传文件", f"{file.filename} -> {target_path}", "API")
        return {"message": "File uploaded", "path": target_path, "size": os.path.getsize(target_path)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Upload failed: {e}")

@app.post("/batch/upload")
def batch_upload(files: List[UploadFile] = File(...), target_dir: Optional[str] = None):
    """Upload multiple files at once."""
    if target_dir is None:
        target_dir = str(UPLOAD_DIR)
    Path(target_dir).mkdir(parents=True, exist_ok=True)
    results = []
    for file in files:
        try:
            target_path = str(Path(target_dir) / file.filename)
            with open(target_path, "wb") as f:
                shutil.copyfileobj(file.file, f)
            results.append({"filename": file.filename, "path": target_path, "size": os.path.getsize(target_path), "ok": True})
        except Exception as e:
            results.append({"filename": file.filename, "error": str(e), "ok": False})
    ok_count = sum(1 for r in results if r["ok"])
    _add_audit("批量上传", f"{ok_count}/{len(files)} 成功 -> {target_dir}", "API")
    return {"results": results, "total": len(files), "success": ok_count}


@app.post("/download")
def download_file(req: DownloadRequest):
    r"""v3.4 修改：支持大文件（175MB+ zip）和复杂 Windows 路径（含 \ : 中文等）。
    原来 GET + query param 容易因 URL 编码导致 400，现改为 POST + JSON body 安全传递路径。
    FileResponse 流式传输大文件无压力，新增 media_type 确保浏览器正确下载。
    """
    if not os.path.exists(req.path):
        raise HTTPException(status_code=404, detail="File not found")
    _add_audit("下载文件", req.path, "API", client_id=getattr(req, 'client_id', None))
    return FileResponse(
        req.path,
        filename=os.path.basename(req.path),
        media_type="application/octet-stream"
    )


@app.post("/list")
def list_files(req: FileListRequest):
    """List directory contents with optional recursive glob and pattern filter (v3.9 P2#10)."""
    try:
        target = Path(req.path)
        if not target.exists():
            raise HTTPException(status_code=404, detail="Path not found")
        if not target.is_dir():
            raise HTTPException(status_code=400, detail="Path is not a directory")
        import fnmatch as _fnmatch
        files = []
        max_items = min(req.max_items, 10000)

        if req.recursive:
            for fpath in target.rglob(req.pattern):
                if len(files) >= max_items:
                    break
                try:
                    st = fpath.stat()
                except OSError:
                    st = None
                files.append({
                    "name": fpath.name,
                    "path": str(fpath),
                    "relative": str(fpath.relative_to(target)),
                    "is_dir": fpath.is_dir(),
                    "size": st.st_size if st and fpath.is_file() else 0,
                    "mtime": datetime.fromtimestamp(st.st_mtime).isoformat() if st else "",
                })
        else:
            with os.scandir(target) as it:
                for entry in it:
                    if _fnmatch.fnmatch(entry.name, req.pattern):
                        try:
                            st = entry.stat()
                        except OSError:
                            st = None
                        files.append({
                            "name": entry.name,
                            "path": os.path.join(req.path, entry.name),
                            "relative": entry.name,
                            "is_dir": entry.is_dir(),
                            "size": st.st_size if st and entry.is_file() else 0,
                            "mtime": datetime.fromtimestamp(st.st_mtime).isoformat() if st else "",
                        })
                    if len(files) >= max_items:
                        break
        return {"path": req.path, "pattern": req.pattern, "recursive": req.recursive,
                "files": files, "count": len(files), "truncated": len(files) >= max_items}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"List failed: {e}")


@app.post("/file/read")
def file_read(req: FileReadRequest):
    """Read file content. offset/limit for line ranges (1-indexed, 0=all)."""
    try:
        path = Path(req.path)
        if not path.exists():
            raise HTTPException(status_code=404, detail=f"File not found: {req.path}")
        # 先检查文件大小，防止大文件撑爆内存
        try:
            file_size = path.stat().st_size
        except OSError:
            file_size = 0
        max_text_bytes = 10 * 1024 * 1024  # 10MB 文本上限
        if req.encoding == "binary":
            if file_size > 1024 * 1024:  # 1MB limit
                data = path.read_bytes()[:1024*1024]
                truncated = True
            else:
                data = path.read_bytes()
                truncated = False
            _add_audit("读取文件", f"{req.path} (binary)", "API", client_id=getattr(req, 'client_id', None))
            return {"content": base64.b64encode(data).decode("ascii"), "encoding": "base64", "size": len(data), "truncated": truncated}
        else:
            if req.encoding != "binary" and file_size > max_text_bytes:
                raise HTTPException(status_code=413, detail=f"File too large ({file_size} bytes, max {max_text_bytes})")
            enc = req.encoding if req.encoding != "auto" else _detect_encoding(path)
            raw = path.read_text(encoding=enc, errors="replace")
            total_chars = len(raw)
            if req.offset > 0 or req.limit > 0:
                lines = raw.splitlines(keepends=True)
                total_lines = len(lines)
                start = max(req.offset - 1, 0) if req.offset > 0 else 0
                end = (start + req.limit) if req.limit > 0 else total_lines
                selected = lines[start:end]
                if req.include_line_numbers:
                    content = "".join(f"{str(i+1).rjust(5)}: {line}" for i, line in enumerate(selected, start=start))
                else:
                    content = "".join(selected)
                _add_audit("读取文件", f"{req.path} (L{start+1}-L{min(end, total_lines)})", "API", client_id=getattr(req, 'client_id', None))
                return {"content": content, "encoding": enc, "total_lines": total_lines,
                        "from_line": start + 1, "to_line": min(end, total_lines), "truncated": False,
                        "include_line_numbers": req.include_line_numbers}
            else:
                if total_chars > 100000:  # 100KB limit
                    content = raw[:100000]
                    truncated = True
                else:
                    content = raw
                    truncated = False
                _add_audit("读取文件", f"{req.path}", "API", client_id=getattr(req, 'client_id', None))
                return {"content": content, "encoding": enc, "size": total_chars, "truncated": truncated}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Read failed: {e}")


@app.post("/file/write")
def file_write(req: FileWriteRequest):
    """Write/append or replace specific line ranges. 支持 encoding=auto 和返回 diff 对比。"""
    try:
        path = Path(req.path)
        path.parent.mkdir(parents=True, exist_ok=True)

        content = req.content

        # parse_escapes: 将字面 \\n \\r \\t 转为真实字符（方便手动拼JSON的场景）
        if req.parse_escapes and content:
            content = content.replace('\\n', '\n').replace('\\r', '\r').replace('\\t', '\t')

        # Guard: reject writes that look like an API error response accidentally
        # being saved as source code. The client likely received an error JSON from
        # another endpoint and passed it as content without checking the HTTP status.
        if content and path.suffix in (".py", ".ps1", ".bat", ".cmd", ".sh", ".js", ".ts", ".go", ".rs", ".c", ".cpp", ".h", ".java", ".rb", ".php"):
            stripped = content.strip()
            if stripped.startswith('{"detail":') or stripped.startswith('{"error":') or stripped in ("File not found", "Not found", "Internal Server Error"):
                raise HTTPException(
                    status_code=422,
                    detail=f"Refusing to write apparent API error response to {path.suffix} file: {stripped[:100]}. "
                           "The content looks like an HTTP error body, not valid source code. "
                           "Check the upstream request that produced this content."
                )

        # 自动检测编码
        # Read encoding: detect from existing file for correct decoding
        # Write encoding: always UTF-8 (JSON body is always UTF-8)
        if req.encoding and req.encoding.lower() not in ("auto", ""):
            read_enc = req.encoding
            write_enc = req.encoding
        else:
            read_enc = _detect_encoding(path) if path.exists() else "utf-8"
            write_enc = "utf-8"

        old_content = ""
        if path.exists():
            try:
                old_content = path.read_text(encoding=read_enc, errors="replace")
            except Exception:
                old_content = ""

        if req.start_line > 0:
            # === Line replace / insert mode ===
            if not path.exists():
                raise HTTPException(status_code=404, detail=f"File not found: {req.path}")
            lines = old_content.splitlines(keepends=True)
            total_lines = len(lines)
            start = max(req.start_line - 1, 0)
            
            if req.insert:
                # 插入模式：在 start_line 之前插入，不替换任何行
                end = start
                mode_name = "插入"
                action_name = "插入文件行"
            else:
                # 替换模式
                end = req.end_line if req.end_line > 0 else total_lines
                end = min(end, total_lines)
                mode_name = "替换"
                action_name = "替换文件行"

            if req.backup:
                backup_path = str(path) + ".bak"
                shutil.copy2(path, backup_path)
            else:
                backup_path = None

            new_lines = content.splitlines(keepends=True)
            if not new_lines and content:
                new_lines = [content + "\n"]

            final_lines = lines[:start] + new_lines + lines[end:]
            final_content = "".join(final_lines)

            with open(path, "w", encoding=write_enc, newline="") as f:
                f.write(final_content)

            # 生成 diff
            import difflib
            diff = "\n".join(difflib.unified_diff(
                old_content.splitlines(keepends=True),
                final_content.splitlines(keepends=True),
                fromfile="before", tofile="after", lineterm=""
            ))

            _add_audit(action_name, f"{req.path} L{start+1}-{end} ({len(new_lines)}行)", "API", client_id=getattr(req, 'client_id', None))
            return {
                "message": f"{mode_name}成功 at line {req.start_line}",
                "path": str(path),
                "size": len(final_content),
                "total_lines": len(final_lines),
                "affected_lines": len(new_lines),
                "backup": backup_path,
                "mode": "insert" if req.insert else "replace",
                "diff": diff[:8000] if diff else "No changes"
            }
        else:
            # === Traditional full write/append mode ===
            if req.backup and not req.append and path.exists():
                shutil.copy2(path, str(path) + ".bak")

            mode = "a" if req.append else "w"
            with open(path, mode, encoding=write_enc, newline="") as f:
                f.write(content)

            new_content = path.read_text(encoding=write_enc, errors="replace")
            import difflib
            diff = "\n".join(difflib.unified_diff(
                old_content.splitlines(keepends=True),
                new_content.splitlines(keepends=True),
                fromfile="before", tofile="after", lineterm=""
            ))

            size = path.stat().st_size
            action = "追加文件" if req.append else "写入文件"
            _add_audit(action, f"{req.path} ({len(content)} chars)", "API", client_id=getattr(req, 'client_id', None))
            return {
                "message": f"{'Appended' if req.append else 'Written'} {len(content)} chars",
                "path": str(path),
                "size": size,
                "diff": diff[:8000] if diff else "No changes"
            }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Write failed: {e}")


@app.post("/file/search")
def file_search(req: FileSearchRequest):
    """Search for files matching a glob pattern."""
    try:
        base = Path(req.path)
        if not base.exists():
            raise HTTPException(status_code=404, detail=f"Path not found: {req.path}")
        matches = []
        iterator = base.rglob(req.pattern) if req.recursive else base.glob(req.pattern)
        for item in iterator:
            if len(matches) >= req.limit:
                break
            matches.append({
                "name": item.name,
                "path": str(item),
                "is_dir": item.is_dir(),
                "size": item.stat().st_size if item.is_file() else 0,
            })
        _add_audit("搜索文件", f"{req.pattern} in {req.path} ({len(matches)}个)", "API", client_id=getattr(req, 'client_id', None))
        return {"pattern": req.pattern, "path": str(base), "matches": matches, "count": len(matches)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Search failed: {e}")


# ==================== Transfer Ticket Endpoints (v3.7) ====================

@app.post("/file/request-download")
def request_file_download(req: DownloadRequest, http_request: Request):
    """Create a download ticket for streaming a file outside the MCP channel.

    The caller receives a short-lived ticket URL, then GETs the actual file
    bytes from /file/transfer/{ticket} via FileResponse streaming.
    """
    if not os.path.exists(req.path):
        raise HTTPException(status_code=404, detail=f"File not found: {req.path}")
    file_size = os.path.getsize(req.path)
    file_name = os.path.basename(req.path)
    ticket = _create_transfer_ticket(
        ticket_type="download",
        path=req.path,
        file_size=file_size,
        file_name=file_name,
        client_id=req.client_id,
    )
    base_url = str(http_request.base_url).rstrip("/")
    ticket_id = ticket["id"]
    _add_audit("请求下载票据", f"{req.path} ({file_size} bytes) -> ticket={ticket_id}",
              "API", client_id=req.client_id)
    return {
        "ticket": ticket_id,
        "download_url": f"{base_url}/file/transfer/{ticket_id}",
        "file_size": file_size,
        "file_name": file_name,
        "expires_in": TRANSFER_TICKET_TTL,
    }


@app.get("/file/transfer/{ticket_id}")
def transfer_download(ticket_id: str):
    """Stream a file previously authorized by a download ticket.

    Single-use: the ticket is consumed on the first successful request.
    """
    ticket = _validate_and_use_transfer_ticket(ticket_id, "download")
    path = ticket["path"]
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail=f"File not found (may have been moved): {path}")
    _add_audit("票据下载文件", f"{path} ({ticket['file_size']} bytes)",
              "API", client_id=ticket.get("client_id"))
    return FileResponse(
        path,
        filename=os.path.basename(path),
        media_type="application/octet-stream",
    )


@app.post("/file/request-upload")
def request_file_upload(req: TransferUploadRequest, http_request: Request):
    """Create an upload ticket for streaming a file outside the MCP channel.

    The caller receives a short-lived ticket URL, then POSTs the actual file
    bytes to /file/transfer/{ticket} as multipart form data.
    """
    # Validate parent directory exists or can be created
    parent = Path(req.target_path).parent
    if not parent.exists():
        try:
            parent.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Cannot create parent directory: {parent}: {e}")
    ticket = _create_transfer_ticket(
        ticket_type="upload",
        path=req.target_path,
        file_size=req.file_size,
        file_name=req.filename or os.path.basename(req.target_path),
        client_id=req.client_id,
    )
    base_url = str(http_request.base_url).rstrip("/")
    ticket_id = ticket["id"]
    _add_audit("请求上传票据", f"{req.target_path} ({req.file_size} bytes) -> ticket={ticket_id}",
              "API", client_id=req.client_id)
    return {
        "ticket": ticket_id,
        "upload_url": f"{base_url}/file/transfer/{ticket_id}",
        "target_path": req.target_path,
        "expires_in": TRANSFER_TICKET_TTL,
    }


@app.post("/file/transfer/{ticket_id}")
def transfer_upload(ticket_id: str, file: UploadFile = File(...)):
    """Accept a file upload authorized by an upload ticket.

    Single-use: the ticket is consumed on the first successful request.
    The uploaded file is written to the target_path specified at ticket creation.
    """
    ticket = _validate_and_use_transfer_ticket(ticket_id, "upload")
    target_path = ticket["path"]
    try:
        first_chunk = file.file.read(256)
        _check_upload_guard(first_chunk, target_path)
        with open(target_path, "wb") as f:
            f.write(first_chunk)
            shutil.copyfileobj(file.file, f)
        file_size = os.path.getsize(target_path)
        _add_audit("票据上传文件", f"{file.filename} -> {target_path} ({file_size} bytes)",
                  "API", client_id=ticket.get("client_id"))
        return {"message": "File uploaded", "path": target_path, "size": file_size}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Upload failed: {e}")


# ==================== Process Management ====================

@app.post("/process/list")
def process_list(req: ProcessListRequest):
    """List running processes using PowerShell Get-Process."""
    sort_map = {"cpu": "CPU", "memory": "WorkingSet64", "name": "Name"}
    sort_key = sort_map.get(req.sort_by, "WorkingSet64")
    ps_cmd = f'Get-Process | Sort-Object -Property {sort_key} -Descending | Select-Object -First {req.limit} Id, ProcessName, CPU, WorkingSet64 | ConvertTo-Json -Compress'
    if req.filter:
        ps_cmd = f'Get-Process -Name "*{req.filter}*" -ErrorAction SilentlyContinue | Sort-Object -Property {sort_key} -Descending | Select-Object -First {req.limit} Id, ProcessName, CPU, WorkingSet64 | ConvertTo-Json -Compress'
    result = _run_ps(ps_cmd, timeout=15)
    if result["returncode"] != 0:
        return {"error": result["stderr"], "processes": []}
    try:
        raw = json.loads(result["stdout"]) if result["stdout"] else []
        if isinstance(raw, dict):
            raw = [raw]
        processes = [{"pid": p.get("Id"), "name": p.get("ProcessName"), "cpu": round(p.get("CPU", 0) or 0, 2), "memory_mb": round((p.get("WorkingSet64", 0) or 0) / 1048576, 1)} for p in raw]
        return {"processes": processes, "count": len(processes)}
    except json.JSONDecodeError:
        return {"error": "Failed to parse output", "raw": result["stdout"][:500], "processes": []}


@app.post("/process/kill")
def process_kill(req: KillProcessRequest):
    """Kill a process by PID or name."""
    if req.pid:
        result = _run_ps(f"Stop-Process -Id {req.pid} -Force -ErrorAction SilentlyContinue")
        _add_audit("结束进程", f"PID: {req.pid}", "API", client_id=getattr(req, 'client_id', None))
        return {"message": f"Kill signal sent to PID {req.pid}", "pid": req.pid}
    elif req.name:
        result = _run_ps(f'Get-Process -Name "*{req.name}*" -ErrorAction SilentlyContinue | Stop-Process -Force')
        _add_audit("结束进程", f"Name: {req.name}", "API", client_id=getattr(req, 'client_id', None))
        return {"message": f"Kill signal sent to processes matching '{req.name}'", "name": req.name}
    else:
        raise HTTPException(status_code=400, detail="Must provide pid or name")


# ==================== Registry ====================

@app.post("/reg/read")
def reg_read(req: RegReadRequest):
    """Read a Windows registry value."""
    try:
        import winreg
        root_map = {"HKCR": winreg.HKEY_CLASSES_ROOT, "HKCU": winreg.HKEY_CURRENT_USER,
                     "HKLM": winreg.HKEY_LOCAL_MACHINE, "HKU": winreg.HKEY_USERS,
                     "HKCC": winreg.HKEY_CURRENT_CONFIG}
        parts = req.key.split("\\", 1)
        root_key = root_map.get(parts[0].upper())
        if root_key is None:
            raise HTTPException(status_code=400, detail=f"Unknown root key: {parts[0]}")
        subkey = parts[1] if len(parts) > 1 else ""
        with winreg.OpenKey(root_key, subkey) as key:
            value, reg_type = winreg.QueryValueEx(key, req.value_name)
        _add_audit("读取注册表", f"{req.key}\\{req.value_name}", "API", client_id=getattr(req, 'client_id', None))
        return {"value": str(value), "type": reg_type, "key": req.key, "value_name": req.value_name}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"Registry key or value not found")
    except Exception as e:
        if "winreg" in str(e) or "No module" in str(e):
            # Fallback: use PowerShell
            ps_cmd = f'(Get-ItemProperty -Path "Registry::{req.key}" -Name "{req.value_name}" -ErrorAction Stop)."{req.value_name}"'
            result = _run_ps(ps_cmd)
            if result["returncode"] == 0:
                _add_audit("读取注册表", f"{req.key}\\{req.value_name}", "API", client_id=getattr(req, 'client_id', None))
                return {"value": result["stdout"], "type": "REG_SZ (via PS)", "key": req.key, "value_name": req.value_name}
            raise HTTPException(status_code=500, detail=f"RegRead failed: {result['stderr']}")
        raise HTTPException(status_code=500, detail=f"RegRead failed: {e}")


@app.post("/reg/write")
def reg_write(req: RegWriteRequest):
    """Write a Windows registry value. Uses PowerShell for safety."""
    type_map = {"REG_SZ": "String", "REG_EXPAND_SZ": "ExpandString", "REG_DWORD": "DWord",
                "REG_QWORD": "QWord", "REG_BINARY": "Binary", "REG_MULTI_SZ": "MultiString"}
    ps_type = type_map.get(req.reg_type, "String")
    data_val = req.data
    if req.reg_type in ("REG_DWORD", "REG_QWORD"):
        data_val = str(int(req.data, 0))  # supports hex with 0x prefix
    ps_cmd = f'Set-ItemProperty -Path "Registry::{req.key}" -Name "{req.value_name}" -Value {data_val} -Type {ps_type} -Force'
    result = _run_ps(ps_cmd)
    if result["returncode"] != 0:
        raise HTTPException(status_code=500, detail=f"RegWrite failed: {result['stderr']}")
    _add_audit("写入注册表", f"{req.key}\\{req.value_name} = {req.data}", "API", client_id=getattr(req, 'client_id', None))
    return {"message": "Registry value written", "key": req.key, "value_name": req.value_name, "data": req.data, "type": req.reg_type}


# ==================== Windows Services ====================

@app.post("/service/list")
def service_list(req: ServiceListRequest):
    """List Windows services."""
    if req.filter:
        ps_cmd = f'Get-Service -Name "*{req.filter}*" -ErrorAction SilentlyContinue | Select-Object Name, DisplayName, Status | ConvertTo-Json -Compress'
    else:
        ps_cmd = 'Get-Service | Select-Object Name, DisplayName, Status | ConvertTo-Json -Compress'
    result = _run_ps(ps_cmd, timeout=15)
    if result["returncode"] != 0:
        return {"error": result["stderr"], "services": []}
    try:
        raw = json.loads(result["stdout"]) if result["stdout"] else []
        if isinstance(raw, dict):
            raw = [raw]
        services = [{"name": s.get("Name"), "display_name": s.get("DisplayName"), "status": s.get("Status")} for s in raw]
        return {"services": services, "count": len(services)}
    except json.JSONDecodeError:
        return {"error": "Failed to parse output", "services": []}


@app.post("/service/start-svc")
def service_start(req: ServiceActionRequest):
    """Start a Windows service."""
    result = _run_ps(f"Start-Service -Name '{req.name}' -PassThru | Select-Object Name, Status | ConvertTo-Json -Compress")
    if result["returncode"] != 0:
        raise HTTPException(status_code=500, detail=f"Failed to start service: {result['stderr']}")
    _add_audit("启动服务", req.name, "API", client_id=getattr(req, 'client_id', None))
    return {"message": f"Service '{req.name}' started", "output": result["stdout"]}


@app.post("/service/stop-svc")
def service_stop_svc(req: ServiceActionRequest):
    """Stop a Windows service."""
    result = _run_ps(f"Stop-Service -Name '{req.name}' -Force -PassThru | Select-Object Name, Status | ConvertTo-Json -Compress")
    if result["returncode"] != 0:
        raise HTTPException(status_code=500, detail=f"Failed to stop service: {result['stderr']}")
    _add_audit("停止服务", req.name, "API", client_id=getattr(req, 'client_id', None))
    return {"message": f"Service '{req.name}' stopped", "output": result["stdout"]}


# ==================== Scheduled Tasks ====================

@app.post("/task/list")
def scheduled_task_list(req: TaskListRequest):
    """List Windows scheduled tasks."""
    if req.filter:
        ps_cmd = f'Get-ScheduledTask -TaskName "*{req.filter}*" -ErrorAction SilentlyContinue | Select-Object TaskName, State, TaskPath | ConvertTo-Json -Compress'
    else:
        ps_cmd = 'Get-ScheduledTask | Select-Object TaskName, State, TaskPath | ConvertTo-Json -Compress'
    result = _run_ps(ps_cmd, timeout=15)
    if result["returncode"] != 0:
        return {"error": result["stderr"], "tasks": []}
    try:
        raw = json.loads(result["stdout"]) if result["stdout"] else []
        if isinstance(raw, dict):
            raw = [raw]
        scheduled = [{"name": t.get("TaskName"), "state": t.get("State"), "path": t.get("TaskPath")} for t in raw]
        return {"tasks": scheduled, "count": len(scheduled)}
    except json.JSONDecodeError:
        return {"error": "Failed to parse output", "tasks": []}


@app.post("/task/create")
def scheduled_task_create(req: TaskScheduleRequest):
    """Create a Windows scheduled task."""
    ps_cmd = f"schtasks /Create /TN '{req.name}' /TR '{req.command}' /SC {req.schedule} /F"
    result = _run_ps(ps_cmd)
    if result["returncode"] != 0:
        raise HTTPException(status_code=500, detail=f"Failed: {result['stderr'] or result['stdout']}")
    _add_audit("创建计划任务", f"{req.name} ({req.schedule})", "API", client_id=getattr(req, 'client_id', None))
    return {"message": f"Scheduled task '{req.name}' created", "schedule": req.schedule}


@app.post("/task/delete")
def scheduled_task_delete(req: TaskDeleteRequest):
    """Delete a Windows scheduled task."""
    result = _run_ps(f"schtasks /Delete /TN '{req.name}' /F")
    if result["returncode"] != 0:
        raise HTTPException(status_code=500, detail=f"Failed: {result['stderr'] or result['stdout']}")
    _add_audit("删除计划任务", req.name, "API", client_id=getattr(req, 'client_id', None))
    return {"message": f"Scheduled task '{req.name}' deleted"}


# ==================== Network Tools ====================

@app.post("/net/scrape")
def net_scrape(req: ScrapeRequest):
    """Fetch a URL and return content as markdown-like text."""
    try:
        import urllib.request
        if not req.url.startswith(("http://", "https://")):
            raise HTTPException(status_code=400, detail="Only http/https URLs allowed")
        request = urllib.request.Request(req.url, headers={"User-Agent": f"{SETTINGS.service_name}/{SETTINGS.app_version}"})
        with urllib.request.urlopen(request, timeout=10) as resp:
            content = resp.read(1024 * 1024)  # 1MB limit
            text = content.decode("utf-8", errors="replace")
        _add_audit("抓取网页", f"{req.url[:80]}", "API", client_id=getattr(req, 'client_id', None))
        return {"url": req.url, "content": text[:50000], "size": len(text), "truncated": len(text) > 50000}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Scrape failed: {e}")


@app.post("/net/ping")
def net_ping(req: PingRequest):
    """Ping a host."""
    count = min(max(req.count, 1), 20)
    result = _run_ps(f"ping -n {count} {req.host}", timeout=count * 5 + 10)
    _add_audit("Ping", f"{req.host} ({count}次)", "API", client_id=getattr(req, 'client_id', None))
    return {"host": req.host, "count": count, "output": result["stdout"], "returncode": result["returncode"]}


@app.post("/net/port-check")
def net_port_check(req: PortCheckRequest):
    """Check if a port is open on a host."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(req.timeout)
        result = sock.connect_ex((req.host, req.port))
        sock.close()
        is_open = result == 0
        _add_audit("端口检查", f"{req.host}:{req.port} -> {'OPEN' if is_open else 'CLOSED'}", "API", client_id=getattr(req, 'client_id', None))
        return {"host": req.host, "port": req.port, "open": is_open, "code": result}
    except Exception as e:
        return {"host": req.host, "port": req.port, "open": False, "error": str(e)}


@app.post("/net/connections")
def net_connections(req: NetConnectionsRequest):
    """List active network connections using PowerShell."""
    ps_cmd = f'Get-NetTCPConnection -ErrorAction SilentlyContinue | Select-Object LocalAddress, LocalPort, RemoteAddress, RemotePort, State, OwningProcess | ConvertTo-Json -Compress'
    result = _run_ps(ps_cmd, timeout=15)
    if result["returncode"] != 0:
        return {"error": result["stderr"], "connections": []}
    try:
        raw = json.loads(result["stdout"]) if result["stdout"] else []
        if isinstance(raw, dict):
            raw = [raw]
        connections = []
        for c in raw:
            entry = {
                "local": f"{c.get('LocalAddress')}:{c.get('LocalPort')}",
                "remote": f"{c.get('RemoteAddress')}:{c.get('RemotePort')}",
                "state": c.get("State"),
                "pid": c.get("OwningProcess"),
            }
            if req.filter:
                searchable = json.dumps(entry).lower()
                if req.filter.lower() not in searchable:
                    continue
            connections.append(entry)
            if len(connections) >= req.limit:
                break
        return {"connections": connections, "count": len(connections)}
    except json.JSONDecodeError:
        return {"error": "Failed to parse output", "connections": []}


# ==================== Clipboard ====================

@app.get("/clipboard")
def get_clipboard():
    """Get current clipboard text content."""
    result = _run_ps("Get-Clipboard -Format Text -ErrorAction SilentlyContinue")
    if result["returncode"] != 0:
        return {"content": "", "error": result["stderr"]}
    _add_audit("读取剪贴板", f"{len(result['stdout'])} chars", "API")
    return {"content": result["stdout"]}


@app.post("/clipboard")
def set_clipboard(req: SetClipboardRequest):
    """Set clipboard text content."""
    # Escape single quotes for PowerShell
    escaped = req.text.replace("'", "''")
    result = _run_ps(f"Set-Clipboard -Value '{escaped}'")
    if result["returncode"] != 0:
        raise HTTPException(status_code=500, detail=f"Failed: {result['stderr']}")
    _add_audit("设置剪贴板", f"{len(req.text)} chars", "API", client_id=getattr(req, 'client_id', None))
    return {"message": "Clipboard set", "length": len(req.text)}


# ==================== Desktop ====================

@app.post("/notification")
def send_notification(req: NotificationRequest):
    """Send a Windows toast notification."""
    title_esc = req.title.replace("'", "''")
    msg_esc = req.message.replace("'", "''")
    ps_cmd = f"""
    [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
    [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
    $template = '<toast><visual><binding template="ToastText02"><text id="1">{title_esc}</text><text id="2">{msg_esc}</text></binding></visual></toast>'
    $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
    $xml.LoadXml($template)
    $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
    [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("{SETTINGS.service_name}").Show($toast)
    """
    result = _run_ps(ps_cmd, timeout=10)
    _add_audit("发送通知", f"{req.title}: {req.message[:50]}", "API", client_id=getattr(req, 'client_id', None))
    return {"message": "Notification sent", "title": req.title}


@app.post("/lock-screen")
def lock_screen():
    """Lock the Windows workstation."""
    result = _run_ps("rundll32.exe user32.dll,LockWorkStation")
    _add_audit("锁屏", "Lock workstation", "API")
    return {"message": "Screen locked"}


# ==================== Event Log ====================

@app.post("/event-log")
def event_log(req: EventLogRequest):
    """Query Windows event log."""
    count = min(max(req.count, 1), 1000)
    level_filter = ""
    if req.level:
        level_map = {"critical": 1, "error": 2, "warning": 3, "information": 4, "verbose": 5}
        level_num = level_map.get(req.level.lower())
        if level_num:
            level_filter = f" | Where-Object Level -le {level_num}"
    ps_cmd = f'Get-WinEvent -LogName "{req.log_name}" -MaxEvents {count}{level_filter} -ErrorAction SilentlyContinue | Select-Object TimeCreated, Id, LevelDisplayName, ProviderName, Message | ConvertTo-Json -Compress'
    result = _run_ps(ps_cmd, timeout=20)
    if result["returncode"] != 0:
        return {"error": result["stderr"], "events": []}
    try:
        raw = json.loads(result["stdout"]) if result["stdout"] else []
        if isinstance(raw, dict):
            raw = [raw]
        events = [{"time": e.get("TimeCreated"), "id": e.get("Id"), "level": e.get("LevelDisplayName"), "provider": e.get("ProviderName"), "message": (e.get("Message") or "")[:200]} for e in raw]
        _add_audit("查询事件日志", f"{req.log_name} ({len(events)}条)", "API", client_id=getattr(req, 'client_id', None))
        return {"events": events, "count": len(events), "log_name": req.log_name}
    except json.JSONDecodeError:
        return {"error": "Failed to parse output", "events": []}


# ==================== Audit ====================

@app.get("/audit")
def get_audit(limit: int = 100):
    return {"log": audit_log[-limit:], "total": len(audit_log)}


# ==================== Service Management ====================

_SERVICE_NAME = SETTINGS.service_name

@app.post("/service/restart")
def service_restart():
    try:
        # 不能直接 net stop && net start，因为 net stop 会杀死当前进程
        # 通过 cmd 延迟执行来绕过
        restart_cmd = f'timeout /t 2 /nobreak >nul && net stop {_SERVICE_NAME} && timeout /t 2 /nobreak >nul && net start {_SERVICE_NAME}'
        subprocess.Popen(["cmd.exe", "/c", restart_cmd], creationflags=subprocess.CREATE_NO_WINDOW)
        _add_audit("重启服务", f"Scheduled restart for {_SERVICE_NAME}", "API")
        return {"message": f"Service {_SERVICE_NAME} restart scheduled"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Restart failed: {e}")

@app.post("/service/stop")
def service_stop():
    try:
        # 延迟执行 net stop，确保 HTTP 响应先返回
        stop_cmd = f'timeout /t 2 /nobreak >nul && net stop {_SERVICE_NAME}'
        subprocess.Popen(["cmd.exe", "/c", stop_cmd], creationflags=subprocess.CREATE_NO_WINDOW)
        _add_audit("停止服务", f"Scheduled stop for {_SERVICE_NAME}", "API")
        return {"message": f"Service {_SERVICE_NAME} stop scheduled"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Stop failed: {e}")

@app.get("/service/autostart")
def get_autostart():
    try:
        result = _run_ps(f"(Get-Service -Name {_SERVICE_NAME} -ErrorAction SilentlyContinue).StartType", timeout=10)
        start_type = result["stdout"].strip() if result["returncode"] == 0 else ""
        enabled = start_type.lower() == "automatic"
        return {"enabled": enabled, "start_type": start_type, "service_name": _SERVICE_NAME}
    except:
        return {"enabled": False, "service_name": _SERVICE_NAME}

@app.post("/service/autostart")
def set_autostart(enable: bool = True):
    try:
        if enable:
            result = _run_ps(f"Set-Service -Name {_SERVICE_NAME} -StartupType Automatic", timeout=15)
            _add_audit("开机自启", f"Enabled for {_SERVICE_NAME}", "API")
            return {"message": "Auto-start enabled", "service_name": _SERVICE_NAME}
        else:
            result = _run_ps(f"Set-Service -Name {_SERVICE_NAME} -StartupType Manual", timeout=15)
            _add_audit("开机自启", f"Disabled for {_SERVICE_NAME}", "API")
            return {"message": "Auto-start disabled", "service_name": _SERVICE_NAME}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed: {e}")

@app.get("/service/info")
def service_info():
    with tasks_lock:
        total = len(tasks)
        running = sum(1 for t in tasks.values() if t.get("status") == "running")
    return {"version": SETTINGS.app_version, "pid": os.getpid(), "uptime_start": datetime.now().isoformat(), "total_tasks": total, "running_tasks": running, "log_dir": str(LOG_DIR), "log_retention_days": LOG_RETENTION_DAYS, "script_path": str(SERVICE_SCRIPT)}

@app.get("/health")
def health():
    with tasks_lock:
        n = len(tasks)
    return {"status": "ok", "service": f"{SETTINGS.app_name} v{SETTINGS.app_version}", "tasks": n}


# ==================== MCP Endpoint for Hermes (v3.6 新增) ====================

def _dispatch_mcp_tool(tool_name: str, args: dict, base_url: str,
                       _client_name: str, _client_ip: str, request_id: Any) -> dict:
    """Sync dispatch for all MCP tools. Runs in a thread via asyncio.to_thread()
    to keep the event loop responsive and prevent CLOSE_WAIT socket leaks (v3.8 fix).

    Previously all tool handlers ran inline inside the async mcp_endpoint,
    blocking the event loop for the duration of every subprocess/file call.
    When a remote MCP client timed out and sent TCP FIN, the blocked loop
    couldn't call close() on the server-side socket → CLOSE_WAIT accumulated.
    """
    if tool_name == "run_command":
        cmd = args.get("command") or args.get("script") or ""
        timeout = int(args.get("timeout", 60))
        shell = (args.get("shell") or "powershell").lower()
        stdin_text = args.get("stdin")  # v3.9 P1#4: stdin pipe for complex commands
        if timeout == 0:
            timeout = None
        # v3.9 P1#7: Working directory memory (per-client persisted cwd)
        client_key = args.get("client_id") or _client_name or ""
        explicit_cwd = args.get("cwd")
        if explicit_cwd:
            cwd = explicit_cwd
            with _client_cwd_lock:
                _client_cwd[client_key] = str(Path(explicit_cwd).resolve())
        else:
            with _client_cwd_lock:
                cwd = _client_cwd.get(client_key)
        # 超时保护：>120s 警告，>600s 强制走异步
        timeout_warning = ""
        MAX_SYNC_TIMEOUT = 600
        if timeout is not None and timeout > MAX_SYNC_TIMEOUT:
            timeout = MAX_SYNC_TIMEOUT
            timeout_warning = f"\n\n⚠️ run_command 同步超时上限 {MAX_SYNC_TIMEOUT}s，已自动截断。超长任务请用 start_long_task 代替。"
        elif timeout is not None and timeout > 120:
            timeout_warning = "\n\n💡 超时较长（>120s），建议改用 start_long_task + get_task_status + get_task_log 异步模式，避免连接泄漏。"
        elif timeout is None:
            timeout_warning = "\n\n⚠️ 无超时限制的同步命令有连接泄漏风险，超长任务请用 start_long_task。"

        if shell == "powershell":
            if cwd:
                cmd = f"Set-Location '{cwd}'; " + cmd
            res = _run_ps(cmd, timeout)
            result_text = f"stdout:\n{res['stdout']}\n\nstderr:\n{res['stderr']}{timeout_warning}"
        elif shell in ("cmd", "python"):
            exe = ["cmd", "/c"] if shell == "cmd" else ["python", "-c"]
            try:
                proc = subprocess.Popen(
                    exe + [cmd],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    stdin=subprocess.PIPE if stdin_text else None,
                    cwd=cwd,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
                stdin_bytes = stdin_text.encode("utf-8") if stdin_text else None
                stdout, stderr = proc.communicate(input=stdin_bytes, timeout=timeout)
                stdout_text = stdout.decode("utf-8", errors="replace").strip()
                stderr_text = stderr.decode("utf-8", errors="replace").strip()
                result_text = f"stdout:\n{stdout_text}\n\nstderr:\n{stderr_text}\nreturncode: {proc.returncode}{timeout_warning}"
            except subprocess.TimeoutExpired:
                proc.kill(); proc.communicate()
                result_text = f"Error: Command timed out after {timeout}s{timeout_warning}"
            except Exception as e:
                result_text = f"Error: {str(e)}"
        else:
            # Fallback: unrecognized shell, try script_path or error
            script_path = args.get("path") or args.get("script_path")
            if script_path and os.path.exists(script_path):
                sync_req = RunSyncRequest(script_path=script_path, args=args.get("args", []), timeout=timeout or 30, client_id=args.get("client_id") or _client_name)
                res = run_script_sync(sync_req)
                result_text = f"stdout:\n{res.get('stdout','')}\n\nstderr:\n{res.get('stderr','')}"
            else:
                result_text = f"未知 shell 类型 '{shell}'，支持: powershell, cmd, python。也可提供 script_path 参数运行 Python 脚本。"
        # Append cwd info
        if cwd:
            result_text += f"\n\n📁 cwd: {cwd}"
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": result_text}]}
        }

    elif tool_name == "fs_read":
        path = args.get("path")
        if not path:
            raise ValueError("path is required")
        if not os.path.exists(path):
            raise ValueError("File not found")
        encoding = args.get("encoding", "utf-8")
        file_size = os.path.getsize(path)
        # v3.7: For large files, return transfer reference instead of inline content
        is_binary = (encoding == "binary")
        threshold = FS_READ_BINARY_THRESHOLD if is_binary else FS_READ_TEXT_THRESHOLD
        if file_size > threshold:
            ticket = _create_transfer_ticket(
                ticket_type="download",
                path=path,
                file_size=file_size,
                file_name=os.path.basename(path),
                client_id=_client_name,
            )
            ticket_id = ticket["id"]
            ref = json.dumps({
                "type": "transfer_reference",
                "method": "download",
                "ticket": ticket_id,
                "download_url": f"{base_url}/file/transfer/{ticket_id}",
                "file_size": file_size,
                "file_name": os.path.basename(path),
                "encoding": encoding,
                "expires_in": TRANSFER_TICKET_TTL,
                "hint": "File too large for inline MCP read. GET the download_url to stream it instead.",
            })
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {"content": [{"type": "text", "text": ref}]}
            }
        # Small file: inline read (original behavior)
        content = file_read(FileReadRequest(path=path, encoding=encoding, client_id=args.get("client_id") or _client_name))
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(content)}]}
        }

    elif tool_name == "fs_write":
        path = args.get("path")
        content = args.get("content", "")
        if not path:
            raise ValueError("path is required")
        # v3.7: For large content, return transfer reference instead of inline write
        if len(content) > TICKET_FILE_THRESHOLD:
            ticket = _create_transfer_ticket(
                ticket_type="upload",
                path=path,
                file_size=len(content),
                file_name=os.path.basename(path),
                client_id=_client_name,
            )
            ticket_id = ticket["id"]
            ref = json.dumps({
                "type": "transfer_reference",
                "method": "upload",
                "ticket": ticket_id,
                "upload_url": f"{base_url}/file/transfer/{ticket_id}",
                "target_path": path,
                "content_size": len(content),
                "expires_in": TRANSFER_TICKET_TTL,
                "hint": "Content too large for inline MCP write. POST the file as multipart/form-data to upload_url instead.",
            })
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {"content": [{"type": "text", "text": ref}]}
            }
        # Small content: inline write (original behavior)
        file_write(FileWriteRequest(path=path, content=content, append=args.get("append", False), client_id=args.get("client_id") or _client_name))
        result_text = f"File written: {path}"
        # v3.9 P2#9: py_compile post-hook for .py files (non-blocking)
        if path.endswith(".py"):
            try:
                import py_compile as _pc
                _pc.compile(path, doraise=True)
            except Exception as e:
                result_text += f"\n⚠️ py_compile 警告 (文件已写入，但语法检查未通过): {str(e)[:200]}"
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": result_text}]}
        }

    elif tool_name == "fs_diff":
        path = args.get("path")
        if not path:
            raise ValueError("path is required for fs_diff")
        result = fs_diff(path, client_id=args.get("client_id") or _client_name)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}
        }

    elif tool_name == "fs_list":
        path = args.get("path", ".")
        pattern = args.get("pattern", "*")
        recursive = args.get("recursive", False)  # v3.9 P2#10
        max_items = int(args.get("max_items", 5000))
        result = list_files(FileListRequest(path=path, pattern=pattern, recursive=recursive,
                                            max_items=max_items, client_id=args.get("client_id") or _client_name))
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}
        }

    elif tool_name == "screenshot":
        save_path = args.get("path")
        result = take_screenshot(save_path)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "clipboard":
        action = args.get("action", "get")
        if action == "set":
            set_clipboard(SetClipboardRequest(text=args.get("text", ""), client_id=args.get("client_id") or _client_name))
            text = "Clipboard set"
        else:
            text = get_clipboard().get("content", "")
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": text}]}
        }

    elif tool_name == "system_info":
        info = {
            "os": "windows",
            "hostname": socket.gethostname(),
            "pid": os.getpid(),
            "version": "3.8-MCP"
        }
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(info)}]}
        }

    elif tool_name == "start_long_task":
        script_path = args.get("script_path")
        if not script_path or not os.path.exists(script_path):
            raise ValueError("script_path 不存在或未提供")
        notify = args.get("notify_on_complete", False)  # v3.9 P1#5: auto callback
        req = RunRequest(
            script_path=script_path,
            args=args.get("args", []),
            python_path=args.get("python_path"),
            client_id=args.get("client_id") or _client_name,
            client_ip=_client_ip,
        )
        result = _run_script_internal(req, notify_on_complete=notify)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "get_task_status":
        task_id = args.get("task_id")
        if not task_id:
            raise ValueError("task_id is required")
        status = _get_status_internal(task_id, _client_ip)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(status)}]}
        }

    elif tool_name == "get_task_log":
        task_id = args.get("task_id")
        max_lines = int(args.get("max_lines", 200))
        if not task_id:
            raise ValueError("task_id is required")
        log = _get_log_internal(task_id, max_lines, _client_ip)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(log)}]}
        }

    elif tool_name == "run_powershell_long":
        cmd = args.get("command", "")
        timeout = int(args.get("timeout", 3000))
        if timeout == 0:
            timeout = None  # 0 = 无超时限制
        timeout_warning = ""
        if timeout is not None and timeout > 3600:
            timeout_warning = "\n\n💡 超时超过 1 小时，长时间任务建议改用 start_long_task 异步模式，避免 MCP 连接泄漏。"
        elif timeout is None:
            timeout_warning = "\n\n⚠️ 无超时限制的同步命令有连接泄漏风险，超长任务请用 start_long_task。"
        result = _run_ps(cmd, timeout)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": f"stdout:\n{result['stdout']}\n\nstderr:\n{result['stderr']}{timeout_warning}"}]}
        }

    elif tool_name == "upload_file":
        target_path = args.get("target_path")
        content_b64 = args.get("content_base64", "")
        filename = args.get("filename") or os.path.basename(target_path) if target_path else "uploaded_file"
        if not target_path:
            raise ValueError("target_path is required")
        # v3.7: If content_base64 is provided and small, process inline (backward compatible).
        # If not provided or too large, return an upload transfer reference.
        if content_b64:
            try:
                content = base64.b64decode(content_b64)
            except Exception:
                raise ValueError("content_base64 decode failed")
            if len(content) <= TICKET_FILE_THRESHOLD:
                # Small file: inline upload (original behavior)
                try:
                    Path(target_path).parent.mkdir(parents=True, exist_ok=True)
                    _check_upload_guard(content[:256], target_path)
                    with open(target_path, "wb") as f:
                        f.write(content)
                    _add_audit("MCP上传(内联)", f"{filename} -> {target_path} ({len(content)} bytes)", "Hermes", client_id=_client_name)
                    return {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {"content": [{"type": "text", "text": f"File uploaded to {target_path}"}]}
                    }
                except HTTPException:
                    raise
                except Exception as e:
                    raise ValueError(f"Upload failed: {str(e)}")
            else:
                raise ValueError(
                    f"content_base64 too large ({len(content)} bytes, > {TICKET_FILE_THRESHOLD} byte threshold). "
                    f"Omit content_base64 to get an upload transfer reference instead."
                )
        # Large file or no content: return transfer reference
        ticket = _create_transfer_ticket(
            ticket_type="upload",
            path=target_path,
            file_size=args.get("file_size", 0),
            file_name=filename,
            client_id=_client_name,
        )
        ticket_id = ticket["id"]
        ref = json.dumps({
            "type": "transfer_reference",
            "method": "upload",
            "ticket": ticket_id,
            "upload_url": f"{base_url}/file/transfer/{ticket_id}",
            "target_path": target_path,
            "expires_in": TRANSFER_TICKET_TTL,
            "hint": "POST your file as multipart/form-data to this URL. Ticket is single-use, expires in 5 minutes.",
        })
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": ref}]}
        }

    elif tool_name == "service_restart":
        name = args.get("name")
        if not name:
            raise ValueError("name is required")
        # 调用原有逻辑
        from fastapi import BackgroundTasks
        # 简化处理，直接调用
        result = service_restart()  # 注意：原函数有延迟执行
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "process_kill":
        pid = args.get("pid")
        name = args.get("name")
        req = KillProcessRequest(pid=pid or 0, name=name or "", client_id=args.get("client_id") or _client_name)
        result = process_kill(req)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "get_audit_log":
        limit = int(args.get("limit", 100))
        result = get_audit(limit)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "stop_task":
        task_id = args.get("task_id")
        if not task_id:
            raise ValueError("task_id is required")
        result = _stop_task_internal(task_id, _client_ip)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "list_tasks":
        result = _list_tasks_internal(_client_ip)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "clear_finished_tasks":
        result = _clear_finished_internal(_client_ip)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "service_list":
        filter_name = args.get("filter", "")
        req = ServiceListRequest(filter=filter_name, client_id=args.get("client_id") or _client_name)
        result = service_list(req)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "service_start":
        name = args.get("name")
        if not name:
            raise ValueError("name is required")
        req = ServiceActionRequest(name=name, client_id=args.get("client_id") or _client_name)
        result = service_start(req)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "service_stop":
        name = args.get("name")
        if not name:
            raise ValueError("name is required")
        req = ServiceActionRequest(name=name, client_id=args.get("client_id") or _client_name)
        result = service_stop_svc(req)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "get_service_info":
        result = service_info()
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "set_autostart":
        enable = args.get("enable", True)
        result = set_autostart(enable)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "health_check":
        result = health()
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "get_config":
        result = get_config()
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "update_config":
        log_dir = args.get("log_dir")
        retention = args.get("log_retention_days")
        req = ConfigUpdate(log_dir=log_dir, log_retention_days=retention, client_id=args.get("client_id") or _client_name)
        result = update_config(req)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "cleanup_logs":
        result = manual_cleanup()
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "download_file":
        path = args.get("path")
        if not path:
            raise ValueError("path is required")
        if not os.path.exists(path):
            raise ValueError("File not found")
        file_size = os.path.getsize(path)
        # v3.7: Files <= 1MB return inline base64 (backward compatible).
        # Files > 1MB return a transfer reference for streaming via REST.
        if file_size > TICKET_FILE_THRESHOLD:
            ticket = _create_transfer_ticket(
                ticket_type="download",
                path=path,
                file_size=file_size,
                file_name=os.path.basename(path),
                client_id=_client_name,
            )
            ticket_id = ticket["id"]
            ref = json.dumps({
                "type": "transfer_reference",
                "method": "download",
                "ticket": ticket_id,
                "download_url": f"{base_url}/file/transfer/{ticket_id}",
                "file_size": file_size,
                "file_name": os.path.basename(path),
                "expires_in": TRANSFER_TICKET_TTL,
                "hint": "GET this URL to stream the file. Ticket is single-use, expires in 5 minutes.",
            })
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {"content": [{"type": "text", "text": ref}]}
            }
        # Small file: inline base64 (original behavior)
        try:
            with open(path, "rb") as f:
                content = f.read()
            b64 = base64.b64encode(content).decode("ascii")
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {"content": [{"type": "text", "text": b64}]}
            }
        except Exception as e:
            raise ValueError(f"Read failed: {str(e)}")

    elif tool_name == "batch_upload":
        files = args.get("files", [])
        results = []
        for f_entry in files:
            target = f_entry.get("target_path")
            b64 = f_entry.get("content_base64", "")
            filename = f_entry.get("filename") or (os.path.basename(target) if target else "uploaded_file")
            file_size = f_entry.get("file_size", 0)
            if not target:
                results.append({"target": None, "ok": False, "error": "target_path is required"})
                continue
            # If content_base64 provided and small, process inline
            if b64:
                try:
                    content = base64.b64decode(b64)
                except Exception:
                    results.append({"target": target, "ok": False, "error": "base64 decode failed"})
                    continue
                if len(content) <= TICKET_FILE_THRESHOLD:
                    try:
                        Path(target).parent.mkdir(parents=True, exist_ok=True)
                        _check_upload_guard(content[:256], target)
                        with open(target, "wb") as fp:
                            fp.write(content)
                        results.append({"target": target, "ok": True, "mode": "inline"})
                    except HTTPException as e:
                        results.append({"target": target, "ok": False, "error": str(e.detail)})
                    except Exception as e:
                        results.append({"target": target, "ok": False, "error": str(e)})
                else:
                    results.append({"target": target, "ok": False,
                        "error": f"content_base64 too large ({len(content)} bytes, > {TICKET_FILE_THRESHOLD} threshold). Omit content_base64 to get a transfer reference."})
            else:
                # Return transfer reference
                try:
                    ticket = _create_transfer_ticket(
                        ticket_type="upload",
                        path=target,
                        file_size=file_size,
                        file_name=filename,
                        client_id=_client_name,
                    )
                    ticket_id = ticket["id"]
                    results.append({
                        "target": target,
                        "ok": True,
                        "mode": "transfer_reference",
                        "ticket": ticket_id,
                        "upload_url": f"{base_url}/file/transfer/{ticket_id}",
                        "expires_in": TRANSFER_TICKET_TTL,
                        "hint": "POST your file as multipart/form-data to upload_url. Single-use, expires in 5 minutes.",
                    })
                except Exception as e:
                    results.append({"target": target, "ok": False, "error": str(e)})
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": json.dumps(results, ensure_ascii=False)}]}
        }

    elif tool_name == "batch_download":
        paths = args.get("paths", [])
        if not paths or not isinstance(paths, list):
            raise ValueError("'paths' must be a non-empty array of file paths")
        # Filter to valid files
        valid_paths = [p for p in paths if os.path.exists(p) and os.path.isfile(p)]
        invalid_paths = [p for p in paths if p not in valid_paths]
        if not valid_paths:
            raise ValueError(f"None of the specified paths exist or are files: {paths}")
        # Create the zip
        zip_result = _create_zip_from_paths(valid_paths)
        if zip_result["zip_path"] is None:
            raise ValueError(f"Failed to create zip: {zip_result.get('errors', 'unknown error')}")
        zip_path = zip_result["zip_path"]
        zip_size = os.path.getsize(zip_path)
        file_name = os.path.basename(zip_path)
        # Add invalid path entries to errors
        for ip in invalid_paths:
            if not os.path.exists(ip):
                zip_result["errors"].append({"path": ip, "error": "File not found"})
            elif os.path.isdir(ip):
                zip_result["errors"].append({"path": ip, "error": "Is a directory, skipped"})
        # Create transfer ticket
        ticket = _create_transfer_ticket(
            ticket_type="download",
            path=zip_path,
            file_size=zip_size,
            file_name=file_name,
            client_id=_client_name,
        )
        _register_zip_for_cleanup(ticket["id"], zip_path)
        ticket_id = ticket["id"]
        ref = json.dumps({
            "type": "transfer_reference",
            "method": "download",
            "ticket": ticket_id,
            "download_url": f"{base_url}/file/transfer/{ticket_id}",
            "file_size": zip_size,
            "file_name": file_name,
            "file_count": zip_result["file_count"],
            "total_size_bytes": zip_result["total_bytes"],
            "errors": zip_result["errors"],
            "expires_in": TRANSFER_TICKET_TTL,
            "hint": "GET this URL to download the zip. Single-use, expires in 5 minutes.",
        }, ensure_ascii=False)
        _add_audit("批量下载zip", f"{zip_result['file_count']} files -> {file_name} ({zip_size} bytes)",
                  "Hermes", client_id=_client_name)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": ref}]}
        }

    elif tool_name == "download_folder":
        folder_path = args.get("path")
        if not folder_path:
            raise ValueError("'path' is required")
        pattern = args.get("pattern", "*")
        recursive = args.get("recursive", True)
        # Validate folder exists
        if not os.path.exists(folder_path):
            raise ValueError(f"Path not found: {folder_path}")
        if not os.path.isdir(folder_path):
            raise ValueError(f"Not a directory: {folder_path}")
        # Create the zip
        zip_result = _create_zip_from_folder(folder_path, pattern, recursive)
        if zip_result["zip_path"] is None:
            first_err = next((e for e in zip_result.get("errors", []) if e.get("error")), {})
            raise ValueError(first_err.get("error", "Failed to create zip: no matching files"))
        zip_path = zip_result["zip_path"]
        zip_size = os.path.getsize(zip_path)
        file_name = os.path.basename(zip_path)
        # Create transfer ticket
        ticket = _create_transfer_ticket(
            ticket_type="download",
            path=zip_path,
            file_size=zip_size,
            file_name=file_name,
            client_id=_client_name,
        )
        _register_zip_for_cleanup(ticket["id"], zip_path)
        ticket_id = ticket["id"]
        ref = json.dumps({
            "type": "transfer_reference",
            "method": "download",
            "ticket": ticket_id,
            "download_url": f"{base_url}/file/transfer/{ticket_id}",
            "file_size": zip_size,
            "file_name": file_name,
            "file_count": zip_result["file_count"],
            "total_size_bytes": zip_result["total_bytes"],
            "errors": zip_result["errors"],
            "pattern": pattern,
            "recursive": recursive,
            "expires_in": TRANSFER_TICKET_TTL,
            "hint": "GET this URL to download the zip. Single-use, expires in 5 minutes.",
        }, ensure_ascii=False)
        _add_audit("文件夹下载zip", f"{folder_path} ({pattern}, recursive={recursive}) -> {file_name} ({zip_size} bytes)",
                  "Hermes", client_id=_client_name)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": ref}]}
        }

    elif tool_name == "process_list":
        filter_name = args.get("filter", "")
        sort_by = args.get("sort_by", "memory")
        limit = int(args.get("limit", 30))
        req = ProcessListRequest(filter=filter_name, sort_by=sort_by, limit=limit, client_id=args.get("client_id") or _client_name)
        result = process_list(req)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "reg_read":
        key = args.get("key")
        value_name = args.get("value_name")
        if not key or not value_name:
            raise ValueError("key and value_name are required")
        req = RegReadRequest(key=key, value_name=value_name, client_id=args.get("client_id") or _client_name)
        result = reg_read(req)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "reg_write":
        key = args.get("key")
        value_name = args.get("value_name")
        data = args.get("data")
        reg_type = args.get("reg_type", "REG_SZ")
        if not key or not value_name or data is None:
            raise ValueError("key, value_name and data are required")
        req = RegWriteRequest(key=key, value_name=value_name, data=data, reg_type=reg_type, client_id=args.get("client_id") or _client_name)
        result = reg_write(req)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "scheduled_task_list":
        filter_name = args.get("filter", "")
        req = TaskListRequest(filter=filter_name, client_id=args.get("client_id") or _client_name)
        result = scheduled_task_list(req)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "create_scheduled_task":
        name = args.get("name")
        command = args.get("command")
        schedule = args.get("schedule")
        if not name or not command or not schedule:
            raise ValueError("name, command and schedule are required")
        req = TaskScheduleRequest(name=name, command=command, schedule=schedule, client_id=args.get("client_id") or _client_name)
        result = scheduled_task_create(req)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "delete_scheduled_task":
        name = args.get("name")
        if not name:
            raise ValueError("name is required")
        req = TaskDeleteRequest(name=name, client_id=args.get("client_id") or _client_name)
        result = scheduled_task_delete(req)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "net_ping":
        host = args.get("host")
        count = int(args.get("count", 4))
        if not host:
            raise ValueError("host is required")
        req = PingRequest(host=host, count=count, client_id=args.get("client_id") or _client_name)
        result = net_ping(req)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "net_port_check":
        host = args.get("host")
        port = int(args.get("port", 0))
        if not host or not port:
            raise ValueError("host and port are required")
        req = PortCheckRequest(host=host, port=port, client_id=args.get("client_id") or _client_name)
        result = net_port_check(req)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "net_connections":
        filter_name = args.get("filter", "")
        limit = int(args.get("limit", 50))
        req = NetConnectionsRequest(filter=filter_name, limit=limit, client_id=args.get("client_id") or _client_name)
        result = net_connections(req)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "send_notification":
        title = args.get("title", "Remote Executor")
        message = args.get("message", "")
        if not message:
            raise ValueError("message is required")
        req = NotificationRequest(title=title, message=message, client_id=args.get("client_id") or _client_name)
        result = send_notification(req)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "lock_screen":
        result = lock_screen()
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    elif tool_name == "get_event_log":
        log_name = args.get("log_name", "System")
        count = int(args.get("count", 20))
        level = args.get("level", "")
        req = EventLogRequest(log_name=log_name, count=count, level=level, client_id=args.get("client_id") or _client_name)
        result = event_log(req)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": str(result)}]}
        }

    # ==================== v3.9 P0 新工具 dispatch ====================
    elif tool_name == "patch_file":
        path = args.get("path")
        old_string = args.get("old_string")
        new_string = args.get("new_string")
        if not path or old_string is None or new_string is None:
            raise ValueError("path, old_string, new_string are required for patch_file")
        backup = args.get("backup", True)
        encoding = args.get("encoding", "utf-8")
        result = patch_file(path, old_string, new_string, backup=backup, encoding=encoding,
                            client_id=args.get("client_id") or _client_name)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}
        }

    elif tool_name == "content_search":
        pattern = args.get("pattern")
        if not pattern:
            raise ValueError("pattern is required for content_search")
        path = args.get("path", ".")
        file_glob = args.get("file_glob", "*")
        recursive = args.get("recursive", True)
        max_results = int(args.get("max_results", 50))
        context_lines = int(args.get("context_lines", 1))
        result = content_search(pattern, path=path, file_glob=file_glob, recursive=recursive,
                                max_results=max_results, context_lines=context_lines,
                                client_id=args.get("client_id") or _client_name)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}
        }

    elif tool_name == "git_commit":
        message = args.get("message")
        if not message:
            raise ValueError("message is required for git_commit")
        repo_path = args.get("repo_path")
        result = git_commit(message, repo_path=repo_path, client_id=args.get("client_id") or _client_name)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}
        }

    else:
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"}
        }


@app.post("/mcp")
async def mcp_endpoint(request: Request):
    """标准 MCP HTTP transport 兼容端点 (v3.6 修复版)
    
    兼容 Hermes / Claude Desktop 的标准 MCP over HTTP (streamable-http / JSON-RPC 风格)。
    
    支持的主要 method:
    - initialize
    - tools/list
    - tools/call  (name + arguments)
    
    同时兼容旧的简单格式 {"method": "...", "params": {...}}
    
    工具列表会动态返回当前支持的所有能力。
    """
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    # 解析 method（支持两种常见格式）
    method = (body.get("method") or "").lower().strip()
    
    # 标准 tools/call 格式: params = {"name": "xxx", "arguments": {...}}
    # 或者 params 直接是 arguments
    params = body.get("params") or {}
    if isinstance(params, dict):
        tool_name = params.get("name") or body.get("name")
        arguments = params.get("arguments") or params.get("args") or body.get("arguments") or {}
    else:
        tool_name = body.get("name")
        arguments = body.get("arguments") or {}

    # 如果是简单旧格式
    if not method and body.get("method"):
        method = body.get("method", "").lower()

    request_id = body.get("id")
    _client_ip = request.client.host if request.client else None
    _client_name = body.get("client_id") or arguments.get("client_id") or request.headers.get("x-client-name")
    # 仅 tools/call 记录审计，initialize / tools/list 是协议握手不记录
    if method == "tools/call" and tool_name:
        _add_audit("MCP调用", f"{method} | tool={tool_name}", "Hermes", client_id=_client_name, ip=_client_ip)

    try:
        # === 1. initialize ===
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {
                        "tools": {"listChanged": True}
                    },
                    "serverInfo": {
                        "name": "windows-executor-mcp",
                        "version": "3.8"
                    }
                }
            }

        # === 2. tools/list ===
        if method == "tools/list":
            tools = MCP_TOOLS
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {"tools": tools}
            }

        # === 3. tools/call ===
        if method == "tools/call":
            tool_name = tool_name or ""
            args = arguments or {}
            base_url = str(request.base_url).rstrip("/")
            # v3.8: Offload entire tool dispatch to a thread so the asyncio event loop
            # stays responsive. This prevents CLOSE_WAIT socket leaks when the remote
            # MCP client times out and closes its side — the event loop can immediately
            # process the TCP FIN and call close() instead of being blocked.
            result = await asyncio.to_thread(
                _dispatch_mcp_tool,
                tool_name, args, base_url, _client_name, _client_ip, request_id
            )
            return result

        # === 旧格式兼容（简单 method 调用） ===
        if method:
            # 这里可以复用旧逻辑或直接映射到上面
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "message": f"Legacy method '{method}' received. 请优先使用 tools/call 格式。"
                }
            }

        # 默认返回
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"message": "MCP endpoint is ready. Use tools/list and tools/call."}
        }

    except Exception as e:
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32603, "message": str(e)}
        }


# ==================== WebSocket ====================

@app.websocket("/ws/log/{ws_task_id}")
async def ws_task_log(websocket: WebSocket, ws_task_id: str):
    await websocket.accept()
    if ws_task_id not in ws_clients:
        ws_clients[ws_task_id] = set()
    ws_clients[ws_task_id].add(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        if ws_task_id in ws_clients:
            ws_clients[ws_task_id].discard(websocket)
            if not ws_clients[ws_task_id]:
                del ws_clients[ws_task_id]

@app.websocket("/ws/all")
async def ws_all_logs(websocket: WebSocket):
    await websocket.accept()
    ws_global_clients.add(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        ws_global_clients.discard(websocket)

@app.websocket("/ws/audit")
async def ws_audit_log(websocket: WebSocket):
    await websocket.accept()
    ws_audit_clients.add(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        ws_audit_clients.discard(websocket)


# ==================== Web UI ====================

@app.get("/", response_class=HTMLResponse)
def web_ui():
    return UI_HTML

UI_HTML = Path(__file__).parent.joinpath("ui_v32.html").read_text(encoding="utf-8")


def _load_persisted_audit():
    """Load persisted audit entries from JSONL file on startup."""
    global _audit_id_counter
    try:
        if not AUDIT_LOG_FILE.exists():
            return
        loaded = 0
        with open(AUDIT_LOG_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    audit_log.append(entry)
                    eid = entry.get("id", 0)
                    if eid > _audit_id_counter:
                        _audit_id_counter = eid
                    loaded += 1
                except (json.JSONDecodeError, KeyError):
                    continue
        if len(audit_log) > AUDIT_MAX:
            del audit_log[:-AUDIT_MAX]
        if loaded:
            print(f"  Loaded {loaded} persisted audit entries from {AUDIT_LOG_FILE.name}")
    except Exception as e:
        print(f"  Warning: failed to load audit log: {e}")


def _cleanup_old_audit_jsonl(max_days: int = 30):
    """Remove audit JSONL entries older than max_days."""
    from datetime import timedelta as _td
    try:
        if not AUDIT_LOG_FILE.exists():
            return
        cutoff = (datetime.now() - _td(days=max_days)).strftime("%Y-%m-%d %H:%M:%S")
        kept = []
        removed = 0
        with open(AUDIT_LOG_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    if entry.get("time", "") >= cutoff:
                        kept.append(line)
                    else:
                        removed += 1
                except (json.JSONDecodeError, KeyError):
                    kept.append(line)
        if removed > 0:
            with open(AUDIT_LOG_FILE, "w", encoding="utf-8") as f:
                for ln in kept:
                    f.write(ln + "\n")
            print(f"  Audit cleanup: removed {removed} entries older than {max_days} days")
    except Exception as e:
        print(f"  Audit cleanup error: {e}")


def _setup_tool_context():
    """Inject import-safe dependencies into split-out tool modules."""
    _ctx.setup(
        run_ps=_run_ps, add_audit=_add_audit, detect_encoding=_detect_encoding,
        log_dir=LOG_DIR, upload_dir=UPLOAD_DIR, temp_dir=TEMP_DIR,
        log_retention_days=LOG_RETENTION_DAYS
    )


_setup_tool_context()


if __name__ == "__main__":
    # 【v3.5 修改】目录创建移入此处，使模块被 multiprocessing spawn re-import 时 import-safe
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    TEMP_DIR.mkdir(parents=True, exist_ok=True)

    # 【v3.5 新增】强制设置 spawn 方法（Windows 默认就是 spawn，明确 + force 防止意外）
    multiprocessing.set_start_method('spawn', force=True)
    print(f"{SETTINGS.app_name} v{SETTINGS.app_version} starting on http://{SETTINGS.host}:{SETTINGS.port}")
    print("multiprocessing start method forced to 'spawn' (Windows safe mode)")
    print("Hermes MCP endpoint: /mcp  (支持 run_command, fs_*, screenshot 等)")
    print(f"Open http://localhost:{SETTINGS.port} for Web UI")

    # v3.9 Phase 2: Refresh dependencies after startup directories are ensured.
    _setup_tool_context()

    subprocess.run(["schtasks", "/Delete", "/TN", "SkyWindowsRemoteExecutorRestart", "/F"], capture_output=True)
    _start_cleanup_thread()
    _start_ticket_cleanup_thread()
    _load_persisted_audit()
    # Periodic audit cleanup (every 24h, keep 30 days)
    import threading as _th
    def _audit_cleanup_loop():
        import time as _t
        while True:
            _t.sleep(86400)
            _cleanup_old_audit_jsonl(max_days=30)
    _th.Thread(target=_audit_cleanup_loop, daemon=True).start()
    print("  Audit JSONL persistence enabled (30-day retention)")

    uvicorn.run(app, host=SETTINGS.host, port=SETTINGS.port, timeout_keep_alive=300)

