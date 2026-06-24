# -*- coding: utf-8 -*-
"""v3.9 P0 tools: patch_file, content_search, git_commit.

These functions are imported by the main module's MCP dispatch.
Dependencies (_add_audit, HTTPException, etc.) are injected via tools._ctx.
"""

import os
import json
import uuid
import shutil
import subprocess
from pathlib import Path
from fastapi import HTTPException

from . import _ctx

# ==================== v3.9 新增工具函数 (P0 痛点修复) ====================

def patch_file(path: str, old_string: str, new_string: str, backup: bool = True,
               encoding: str = "utf-8", client_id: str = None) -> dict:
    """远程文件 patch 工具 (v3.9 P0 最高优先级新增)

    解决原先 "download → 本地编辑 → upload" 的三步痛苦流程。
    - 精确字符串替换（支持多行 old_string，建议带上下文保证唯一性）
    - 自动 .bak 备份
    - .py 文件自动使用 py_compile 做语法检查，失败自动回滚（不修改原文件）
    - 返回 unified diff 预览 + 操作结果
    参考本地 patch 机制 + file_write 的 diff 逻辑实现。
    """
    p = Path(path)
    if not p.exists():
        raise ValueError(f"File not found: {path}")

    # 先读取原始内容
    try:
        old_content = p.read_text(encoding=encoding, errors="replace")
    except Exception:
        old_content = p.read_text(encoding="utf-8", errors="replace")

    if old_string not in old_content:
        raise HTTPException(
            status_code=400,
            detail="old_string 未在文件中找到。请提供唯一上下文片段（建议 3-5 行），或使用更精确的 old_string。"
        )

    new_content = old_content.replace(old_string, new_string, 1)  # 只替换第一次出现，保证安全

    # .py 文件先做语法检查（写入临时文件验证，不污染原文件）
    if p.suffix.lower() == ".py":
        import py_compile
        import tempfile
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8", newline="") as tmp:
            tmp.write(new_content)
            tmp_path = tmp.name
        try:
            py_compile.compile(tmp_path, doraise=True)
        except py_compile.PyCompileError as e:
            try:
                os.unlink(tmp_path)
            except:
                pass
            raise HTTPException(
                status_code=422,
                detail=f"Python 语法检查失败，patch 被拒绝: {str(e)}"
            )
        finally:
            try:
                os.unlink(tmp_path)
            except:
                pass

    # 通过检查后才备份 + 写入
    backup_path = None
    if backup:
        backup_path = str(p) + ".bak"
        try:
            shutil.copy2(p, backup_path)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Backup failed: {e}")

    try:
        with open(p, "w", encoding=encoding, newline="") as f:
            f.write(new_content)
    except Exception as e:
        # 失败尝试回滚备份
        if backup_path and os.path.exists(backup_path):
            try:
                shutil.copy2(backup_path, p)
            except:
                pass
        raise HTTPException(status_code=500, detail=f"Write failed after patch: {e}")

    # 生成 diff 预览
    import difflib
    diff = "\n".join(difflib.unified_diff(
        old_content.splitlines(keepends=True),
        new_content.splitlines(keepends=True),
        fromfile="before.py", tofile="after.py", lineterm=""
    ))

    _ctx._add_audit("远程Patch", f"{path} (backup={backup})", "MCP", client_id=client_id)

    return {
        "success": True,
        "path": str(p),
        "backup": backup_path,
        "replaced_bytes": len(new_string) - len(old_string),
        "syntax_checked": p.suffix.lower() == ".py",
        "diff_preview": diff[:6000] if diff else "No visible diff",
        "message": "Patch 成功应用"
    }


def content_search(pattern: str, path: str = ".", file_glob: str = "*", recursive: bool = True,
                   max_results: int = 50, context_lines: int = 1, client_id: str = None) -> dict:
    """远程内容搜索工具 (v3.9 P0 新增，替代低效的 dir + findstr)

    优先使用 ripgrep (rg) 如果系统已安装（推荐 scoop install ripgrep 或 choco），速度极快且支持正则。
    否则回退到纯 Python pathlib + re 递归搜索。
    返回匹配文件、行号、匹配行内容 + 上下文。
    """
    base = Path(path).resolve()
    if not base.exists():
        raise HTTPException(status_code=404, detail=f"Path not found: {path}")

    results = []
    used_rg = False
    rg_exe = shutil.which("rg")

    if rg_exe:
        used_rg = True
        try:
            cmd = [
                rg_exe, "--json", "-i",  # case insensitive
                "--max-count", "3",      # 每个文件最多3处
                "--context", str(context_lines),
                pattern
            ]
            if file_glob and file_glob != "*":
                cmd += ["--glob", file_glob]
            if not recursive:
                cmd += ["--maxdepth", "1"]
            cmd += [str(base)]

            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=25, creationflags=subprocess.CREATE_NO_WINDOW)
            for line in proc.stdout.strip().split("\n"):
                if not line.strip():
                    continue
                try:
                    j = json.loads(line)
                    if j.get("type") == "match":
                        data = j.get("data", {})
                        path_str = data.get("path", {}).get("text", "")
                        line_num = data.get("line_number", 0)
                        lines = data.get("lines", {})
                        text = lines.get("text", "").rstrip("\n") if isinstance(lines, dict) else str(lines).rstrip("\n")
                        results.append({
                            "file": path_str,
                            "line": line_num,
                            "content": text[:300],
                            "context_before": "",  # rg json context 较复杂，简化处理
                            "context_after": ""
                        })
                        if len(results) >= max_results:
                            break
                except Exception:
                    continue
        except Exception as e:
            # rg 失败则回退 python
            used_rg = False
            results = []

    if not used_rg or not results:
        # 纯 Python 回退实现
        import re
        try:
            regex = re.compile(pattern, re.IGNORECASE)
        except re.error:
            regex = re.compile(re.escape(pattern), re.IGNORECASE)

        iterator = base.rglob(file_glob) if recursive else base.glob(file_glob)
        for fpath in iterator:
            if len(results) >= max_results:
                break
            if not fpath.is_file():
                continue
            try:
                text = fpath.read_text(encoding="utf-8", errors="ignore")
                for i, line in enumerate(text.splitlines(), 1):
                    if regex.search(line):
                        # 取上下文
                        lines = text.splitlines()
                        start = max(0, i - 1 - context_lines)
                        end = min(len(lines), i + context_lines)
                        ctx_before = "\n".join(lines[start:i-1]) if i > 1 else ""
                        ctx_after = "\n".join(lines[i:end]) if i < len(lines) else ""
                        results.append({
                            "file": str(fpath),
                            "line": i,
                            "content": line[:300],
                            "context_before": ctx_before[:200],
                            "context_after": ctx_after[:200]
                        })
                        if len(results) >= max_results:
                            break
            except Exception:
                continue

    _ctx._add_audit("内容搜索", f"{pattern} in {path} ({len(results)} matches, rg={used_rg})", "MCP", client_id=client_id)
    return {
        "pattern": pattern,
        "path": str(base),
        "file_glob": file_glob,
        "recursive": recursive,
        "matches": results,
        "count": len(results),
        "used_ripgrep": used_rg,
        "message": "使用 ripgrep 加速" if used_rg else "使用 Python 回退搜索（建议安装 ripgrep 获得更好体验）"
    }


def git_commit(message: str, repo_path: str = None, client_id: str = None) -> dict:
    """Git 提交专用工具 (v3.9 P0 新增)

    彻底解决 PowerShell/CMD 中文 commit message + 冒号/引号导致的解析炸裂问题。
    实现方式：将 message 写入临时 UTF-8 文件，然后使用 `git commit -F <file>` 提交。
    自动处理 cwd 和异常清理。
    """
    if not message or not message.strip():
        raise HTTPException(status_code=400, detail="commit message 不能为空")

    if repo_path is None:
        repo_path = str(Path.cwd())
    repo = Path(repo_path).resolve()
    if not repo.exists() or not (repo / ".git").exists():
        raise HTTPException(status_code=400, detail=f"Not a valid git repository: {repo_path}")

    # 创建临时 message 文件（UTF-8，避免 cmd 编码问题）
    tmp_msg = _ctx.TEMP_DIR / f"gitmsg_{uuid.uuid4().hex[:10]}.txt"
    try:
        tmp_msg.write_text(message.strip() + "\n", encoding="utf-8")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to write temp message file: {e}")

    try:
        # 使用 subprocess + cwd 方式，最干净
        proc = subprocess.run(
            ["git", "commit", "-F", str(tmp_msg)],
            cwd=str(repo),
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=30
        )
        stdout = proc.stdout.strip()
        stderr = proc.stderr.strip()
        success = proc.returncode == 0

        if success:
            _ctx._add_audit("Git提交", f"{repo.name}: {message[:60]}...", "MCP", client_id=client_id)
        else:
            _ctx._add_audit("Git提交失败", f"{repo.name}: {stderr[:100]}", "MCP", client_id=client_id)

        return {
            "success": success,
            "repo": str(repo),
            "stdout": stdout,
            "stderr": stderr,
            "message_preview": message[:80] + ("..." if len(message) > 80 else ""),
            "temp_message_file": str(tmp_msg)
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "git commit timeout (30s)"}
    except Exception as e:
        return {"success": False, "error": str(e)}
    finally:
        try:
            if tmp_msg.exists():
                tmp_msg.unlink()
        except:
            pass



