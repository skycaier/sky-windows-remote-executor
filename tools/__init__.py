# -*- coding: utf-8 -*-
# tools/__init__.py
# Sky Windows Remote Executor v3.9 — Domain tool modules
#
# Architecture:
#   _ctx.py        — Shared runtime context (injected by main module at startup)
#   mcp_schema.py  — MCP tools/list schema array (pure JSON data, ~400 lines)
#   patch_tools.py — v3.9 P0 tools: patch_file, content_search, git_commit
#   desktop_tools.py — Screenshot, clipboard, notification, lock screen, event log
#
# Each tool module imports shared deps from ._ctx (set by main module before use).
