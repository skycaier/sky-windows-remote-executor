# Sky Windows Remote Executor

[English](README.md) | [简体中文](README.zh-CN.md)

Sky Windows Remote Executor 是一个运行在 Windows 主机上的 FastAPI + MCP 远程执行服务，面向 AI Agent、自动化脚本、远程维护和本机代理工作流。

它不是简单的 SSH 包装器，而是一个常驻的 HTTP/MCP 服务，提供 Web UI、REST API、MCP 工具、任务日志、审计记录和大文件传输票据。默认只监听 `127.0.0.1`，适合先在本机或受信任隧道内使用。

## 核心能力

- Web UI：查看任务、日志、配置、文件传输、审计事件和服务状态。
- 命令执行：同步或异步执行 Python 脚本、PowerShell、CMD 和 Python 单行命令。
- MCP 接入：通过 `/mcp` 暴露工具给 Codex、Claude Desktop 或其他 MCP 客户端。
- 文件操作：列目录、读写文件、搜索内容、精确 patch、上传、下载、批量下载和文件夹打包下载。
- Windows 管理：进程、服务、注册表、计划任务、网络连接、事件日志、通知和锁屏。
- 桌面辅助：截图、剪贴板读取/写入、Toast 通知。
- 运行维护：健康检查、配置读取/更新、日志清理、任务清理、审计查询。
- 大文件传输：MCP 只返回短期 `transfer_reference`，实际字节通过一次性 REST URL 流式传输。

## 安全提醒

这个服务可以执行命令、写文件、改注册表、杀进程、管理服务和操作当前 Windows 桌面。请把它当成高权限远程控制入口。

默认配置只绑定 `127.0.0.1`。如果要暴露到其他机器，请放在可信的防火墙、VPN、SSH 隧道或反向代理后面，并先阅读 [SECURITY.md](SECURITY.md)。

项目当前不内置多用户鉴权、权限分级或公网暴露保护。不要直接把端口开放到公网。

## 快速启动

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -u windows_remote_executor.py
```

打开 Web UI：

```text
http://localhost:8765
```

MCP 端点：

```text
http://localhost:8765/mcp
```

## Windows 批处理脚本

| 脚本 | 用途 |
| --- | --- |
| `start-dev.bat` | 前台开发模式启动，使用仓库内 `.wre-data` 作为运行数据目录。 |
| `start-silent.bat` | 使用 `pythonw` 静默后台启动。 |
| `start-service.bat` | 启动已安装的 Windows 服务；未安装时回退到前台模式。 |
| `install-service.bat` | 使用 NSSM 安装为 Windows 服务。 |
| `uninstall-service.bat` | 卸载 NSSM 服务。 |

NSSM 不随仓库分发。请自行安装 NSSM，并把 `nssm.exe` 放进 `PATH`，或复制到这些脚本旁边后再运行 `install-service.bat`。

## 配置项

通过环境变量配置：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `WRE_APP_NAME` | `Sky Windows Remote Executor` | Web UI 和服务显示名。 |
| `WRE_SERVICE_NAME` | `SkyWindowsRemoteExecutor` | Windows 服务名。 |
| `WRE_HOST` | `127.0.0.1` | Uvicorn 监听地址。 |
| `WRE_PORT` | `8765` | HTTP/MCP 端口。 |
| `WRE_DATA_DIR` | `%ProgramData%\SkyWindowsRemoteExecutor` | 运行数据根目录。 |
| `WRE_LOG_DIR` | `%WRE_DATA_DIR%\logs` | 任务日志和服务日志目录。 |
| `WRE_UPLOAD_DIR` | `%WRE_DATA_DIR%\uploads` | 默认上传目录。 |
| `WRE_TEMP_DIR` | `%WRE_DATA_DIR%\temp` | 临时 zip 和传输文件目录。 |
| `WRE_LOG_RETENTION_DAYS` | `7` | 任务日志保留天数。 |
| `WRE_AUTOSTART_TASK_NAME` | `SkyWindowsRemoteExecutorAutoStart` | 开机自启计划任务名。 |

示例：

```powershell
$env:WRE_HOST = "0.0.0.0"
$env:WRE_DATA_DIR = "D:\WindowsRemoteExecutor"
.\venv\Scripts\python.exe -u windows_remote_executor.py
```

## REST API 功能

### 配置、健康和维护

| 端点 | 功能 |
| --- | --- |
| `GET /health` | 健康检查，返回服务状态、任务数和基本信息。 |
| `GET /config` | 读取日志目录、上传目录和日志保留天数。 |
| `POST /config` | 更新可运行时调整的配置项。 |
| `POST /config/cleanup-now` | 手动清理过期任务日志。 |
| `GET /audit` | 查询审计日志。 |

### 任务和命令执行

| 端点 | 功能 |
| --- | --- |
| `POST /run` | 后台运行 Python 脚本，返回 `task_id`。 |
| `POST /run-sync` | 同步运行脚本，直接返回 stdout、stderr 和退出码。 |
| `POST /powershell` | 后台执行 PowerShell 命令。 |
| `POST /powershell-sync` | 同步执行 PowerShell 命令。 |
| `POST /stop/{task_id}` | 停止指定后台任务。 |
| `GET /status/{task_id}` | 查询任务状态。 |
| `GET /log/{task_id}` | 读取任务日志，支持限制最大行数。 |
| `GET /tasks` | 查看任务列表。 |
| `POST /tasks/clear-finished` | 清除已完成任务记录。 |

### 文件和传输

| 端点 | 功能 |
| --- | --- |
| `POST /upload` | 上传单个文件到指定路径。 |
| `POST /batch/upload` | 批量上传多个文件。 |
| `POST /download` | 下载单个文件。 |
| `POST /list` | 列出目录内容，支持 glob 模式。 |
| `POST /file/read` | 读取文件内容，支持文本编码和二进制 base64。 |
| `POST /file/write` | 写入或追加文件内容，Python 文件写入后会做语法检查提示。 |
| `POST /file/search` | 搜索文件内容。 |
| `POST /file/request-download` | 创建短期下载票据。 |
| `GET /file/transfer/{ticket_id}` | 使用下载票据流式获取文件。 |
| `POST /file/request-upload` | 创建短期上传票据。 |
| `POST /file/transfer/{ticket_id}` | 使用上传票据上传文件。 |

### Windows 系统管理

| 端点 | 功能 |
| --- | --- |
| `POST /process/list` | 列出进程，支持过滤、排序和数量限制。 |
| `POST /process/kill` | 按 PID 或进程名结束进程。 |
| `POST /reg/read` | 读取 Windows 注册表值。 |
| `POST /reg/write` | 写入 Windows 注册表值。 |
| `POST /service/list` | 列出 Windows 服务。 |
| `POST /service/start-svc` | 启动指定 Windows 服务。 |
| `POST /service/stop-svc` | 停止指定 Windows 服务。 |
| `POST /service/restart` | 重启指定 Windows 服务。 |
| `POST /service/stop` | 停止当前远程执行器服务进程。 |
| `GET /service/info` | 查看执行器服务信息、PID、运行时长、任务数和日志配置。 |
| `GET /service/autostart` | 查看开机自启状态。 |
| `POST /service/autostart` | 启用或关闭开机自启。 |
| `POST /task/list` | 列出 Windows 计划任务。 |
| `POST /task/create` | 创建 Windows 计划任务。 |
| `POST /task/delete` | 删除 Windows 计划任务。 |

### 网络、桌面和事件

| 端点 | 功能 |
| --- | --- |
| `POST /net/scrape` | 获取网页内容片段。 |
| `POST /net/ping` | Ping 指定主机。 |
| `POST /net/port-check` | 检查目标主机端口是否可连接。 |
| `POST /net/connections` | 列出网络连接。 |
| `GET /clipboard` | 读取剪贴板文本。 |
| `POST /clipboard` | 写入剪贴板文本。 |
| `POST /notification` | 在 Windows 桌面弹出 Toast 通知。 |
| `POST /lock-screen` | 锁定 Windows 工作站。 |
| `POST /event-log` | 查询 Windows 事件日志。 |

### 实时通道和页面

| 端点 | 功能 |
| --- | --- |
| `POST /mcp` | MCP JSON-RPC 入口。 |
| `GET /` | Web UI 首页。 |
| `WebSocket /ws/log/{task_id}` | 实时订阅单个任务日志。 |
| `WebSocket /ws/all` | 实时订阅全部任务状态变化。 |
| `WebSocket /ws/audit` | 实时订阅审计事件。 |

## MCP 工具总览

MCP 客户端通过 `tools/list` 获取完整 schema，通过 `tools/call` 调用工具。更多示例见 [docs/mcp-guide.md](docs/mcp-guide.md) 和 [examples/codex-mcp-config.json](examples/codex-mcp-config.json)。

### 命令和长任务

| 工具 | 功能 |
| --- | --- |
| `run_command` | 同步执行 PowerShell、CMD 或 Python 命令，返回 stdout、stderr 和 returncode。 |
| `start_long_task` | 启动后台长任务，适合耗时脚本。 |
| `get_task_status` | 查询后台任务状态。 |
| `get_task_log` | 读取后台任务日志。 |
| `run_powershell_long` | 执行长时间 PowerShell 命令。 |
| `stop_task` | 停止后台任务。 |
| `list_tasks` | 列出任务。 |
| `clear_finished_tasks` | 清理已完成任务记录。 |

### 文件、搜索和传输

| 工具 | 功能 |
| --- | --- |
| `fs_read` | 读取文件，小文件内联返回，大文件返回下载票据。 |
| `fs_write` | 写入或追加文件，小内容内联写入，大内容返回上传票据。 |
| `fs_diff` | 查看文件在 Git 工作区中的 diff。 |
| `fs_list` | 列出目录，支持 glob。 |
| `content_search` | 内容搜索，优先使用 ripgrep，找不到时回退到 Python。 |
| `patch_file` | 用 old/new 字符串精确替换文件内容，可自动备份和校验 Python 语法。 |
| `upload_file` | 上传单个文件，支持内联 base64 和大文件票据模式。 |
| `download_file` | 下载单个文件，支持内联 base64 和大文件票据模式。 |
| `batch_upload` | 批量上传多个文件。 |
| `batch_download` | 将多个远程文件打包为 zip 后下载。 |
| `download_folder` | 将远程文件夹按 glob/递归规则打包为 zip 后下载。 |

### Windows 系统管理

| 工具 | 功能 |
| --- | --- |
| `process_list` | 列出进程。 |
| `process_kill` | 按 PID 或名称结束进程。 |
| `service_list` | 列出 Windows 服务。 |
| `service_start` | 启动服务。 |
| `service_stop` | 停止服务。 |
| `service_restart` | 重启服务。 |
| `get_service_info` | 获取执行器服务信息。 |
| `set_autostart` | 设置执行器开机自启。 |
| `reg_read` | 读取注册表值。 |
| `reg_write` | 写入注册表值。 |
| `scheduled_task_list` | 列出计划任务。 |
| `create_scheduled_task` | 创建计划任务。 |
| `delete_scheduled_task` | 删除计划任务。 |

### 网络、桌面和诊断

| 工具 | 功能 |
| --- | --- |
| `screenshot` | 截取当前 Windows 桌面，可保存文件或返回 base64。 |
| `clipboard` | 读取或设置剪贴板文本。 |
| `system_info` | 获取系统、主机名、进程 ID 和服务版本等信息。 |
| `net_ping` | Ping 主机。 |
| `net_port_check` | 检查端口连接。 |
| `net_connections` | 查看网络连接。 |
| `send_notification` | 发送 Windows Toast 通知。 |
| `lock_screen` | 锁定 Windows 工作站。 |
| `get_event_log` | 查询 Windows 事件日志。 |
| `get_audit_log` | 查询执行器审计日志。 |
| `health_check` | 执行健康检查。 |
| `get_config` | 读取执行器配置。 |
| `update_config` | 更新执行器配置。 |
| `cleanup_logs` | 清理过期日志。 |
| `git_commit` | 在指定 Git 仓库中提交当前修改。 |

## 大文件传输机制

MCP 适合控制，不适合直接塞大文件。这个项目对大文件采用两段式传输：

1. MCP 工具返回 `transfer_reference`，里面包含一次性 `download_url` 或 `upload_url`。
2. 客户端再用普通 HTTP GET/POST 去传输真实文件。

票据默认短期有效，使用后失效。这样可以避免 MCP 请求体过大，也能让浏览器或脚本直接流式下载 zip、大模型文件、视频素材等内容。

## 开发

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

## 许可证

MIT。详见 [LICENSE](LICENSE)。
