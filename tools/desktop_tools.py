# -*- coding: utf-8 -*-
"""Desktop tools: screenshot, clipboard, notification, lock screen, event log.

All functions are plain callables used by both REST endpoint wrappers and MCP dispatch.
"""

import os
import json
import time as _time
from pathlib import Path
from typing import Optional
from fastapi import HTTPException

from . import _ctx


def take_screenshot(save_path: Optional[str] = None, client_id: str = None) -> dict:
    """Take a desktop screenshot using PowerShell + .NET (no extra Python deps)."""
    if not save_path:
        save_path = str(_ctx.LOG_DIR / f"screenshot_{int(_time.time())}.png")
    Path(save_path).parent.mkdir(parents=True, exist_ok=True)
    ps_cmd = rf'''
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    $bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bmp = New-Object System.Drawing.Bitmap($bounds.Width, $bounds.Height)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
    $bmp.Save("{save_path}", [System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose()
    $bmp.Dispose()
    Write-Output "Screenshot saved to {save_path}"
    '''
    result = _ctx._run_ps(ps_cmd)
    if os.path.exists(save_path):
        return {
            "success": True, "path": save_path,
            "size": os.path.getsize(save_path), "message": "截图成功"
        }
    return {
        "success": False,
        "error": result.get("stderr") or result.get("stdout") or "截图失败"
    }


def get_clipboard(client_id: str = None) -> dict:
    """Get current clipboard text content."""
    result = _ctx._run_ps("Get-Clipboard -Format Text -ErrorAction SilentlyContinue")
    if result["returncode"] != 0:
        return {"content": "", "error": result["stderr"]}
    _ctx._add_audit("读取剪贴板", f"{len(result['stdout'])} chars", "API", client_id=client_id)
    return {"content": result["stdout"]}


def set_clipboard(text: str, client_id: str = None) -> dict:
    """Set clipboard text content."""
    escaped = text.replace("'", "''")
    result = _ctx._run_ps(f"Set-Clipboard -Value '{escaped}'")
    if result["returncode"] != 0:
        raise HTTPException(status_code=500, detail=f"Failed: {result['stderr']}")
    _ctx._add_audit("设置剪贴板", f"{len(text)} chars", "API", client_id=client_id)
    return {"message": "Clipboard set", "length": len(text)}


def send_notification(title: str, message: str, client_id: str = None) -> dict:
    """Send a Windows toast notification."""
    title_esc = title.replace("'", "''")
    msg_esc = message.replace("'", "''")
    ps_cmd = f"""
    [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
    [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
    $template = '<toast><visual><binding template="ToastText02"><text id="1">{title_esc}</text><text id="2">{msg_esc}</text></binding></visual></toast>'
    $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
    $xml.LoadXml($template)
    $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
    [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("SkyWindowsRemoteExecutor").Show($toast)
    """
    _ctx._run_ps(ps_cmd, timeout=10)
    _ctx._add_audit("发送通知", f"{title}: {message[:50]}", "API", client_id=client_id)
    return {"message": "Notification sent", "title": title}


def lock_screen(client_id: str = None) -> dict:
    """Lock the Windows workstation."""
    _ctx._run_ps("rundll32.exe user32.dll,LockWorkStation")
    _ctx._add_audit("锁屏", "Lock workstation", "API", client_id=client_id)
    return {"message": "Screen locked"}


def get_event_log(log_name: str = "System", count: int = 20, level: str = "",
                  client_id: str = None) -> dict:
    """Query Windows event log."""
    count = min(max(count, 1), 1000)
    level_filter = ""
    if level:
        level_map = {"critical": 1, "error": 2, "warning": 3, "information": 4, "verbose": 5}
        level_num = level_map.get(level.lower())
        if level_num:
            level_filter = f" | Where-Object Level -le {level_num}"
    ps_cmd = f'Get-WinEvent -LogName "{log_name}" -MaxEvents {count}{level_filter} -ErrorAction SilentlyContinue | Select-Object TimeCreated, Id, LevelDisplayName, ProviderName, Message | ConvertTo-Json -Compress'
    result = _ctx._run_ps(ps_cmd, timeout=20)
    if result["returncode"] != 0:
        return {"error": result["stderr"], "events": []}
    try:
        raw = json.loads(result["stdout"]) if result["stdout"] else []
        if isinstance(raw, dict):
            raw = [raw]
        events = [{
            "time": e.get("TimeCreated", ""), "id": e.get("Id"),
            "level": e.get("LevelDisplayName"), "source": e.get("ProviderName"),
            "message": (e.get("Message") or "")[:500]
        } for e in raw]
        _ctx._add_audit("查询事件日志", f"{log_name} ({len(events)} events)", "API", client_id=client_id)
        return {"events": events, "count": len(events)}
    except json.JSONDecodeError:
        return {"error": "Failed to parse output", "events": []}
