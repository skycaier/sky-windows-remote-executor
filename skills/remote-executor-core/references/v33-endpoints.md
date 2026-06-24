# Remote Executor v3.5 完整端点清单

> 从 `C:\SkyWindowsRemoteExecutor\windows_remote_executor.py` 提取

## 核心层 (Core)

| 端点 | 方法 | 说明 |
|------|------|------|
| `/health` | GET | 健康检查 |
| `/config` | GET/POST | 配置管理 |
| `/config/cleanup-now` | POST | 手动清理旧日志 |
| `/run` | POST | 异步运行脚本 |
| `/run-sync` | POST | 同步运行脚本 |
| `/stop/{task_id}` | POST | 停止任务 |
| `/status/{task_id}` | GET | 任务状态 |
| `/log/{task_id}` | GET | 任务日志 |
| `/tasks` | GET | 列出所有任务 |
| `/tasks/clear-finished` | POST | 清理已完成任务 |
| `/powershell` | POST | 异步 PowerShell |
| `/powershell-sync` | POST | 同步 PowerShell |
| `/upload` | POST | 单文件上传 |
| `/batch/upload` | POST | 批量上传 |
| `/download` | POST | 下载文件 |
| `/list` | POST | 列出目录 |
| `/audit` | GET | 审计日志 |
| `/service/restart` | POST | 重启服务 |
| `/service/stop` | POST | 停止服务 |
| `/service/autostart` | GET/POST | 开机自启管理 |
| `/service/info` | GET | 服务信息 |

## 文件层 (File)

| 端点 | 方法 | 说明 |
|------|------|------|
| `/file/read` | POST | 读取文件（文本/二进制） |
| `/file/write` | POST | 写入/追加文件 |
| `/file/search` | POST | 搜索文件 |

## 系统层 (System)

| 端点 | 方法 | 说明 |
|------|------|------|
| `/process/list` | POST | 列出进程 |
| `/process/kill` | POST | 结束进程 |
| `/reg/read` | POST | 读取注册表 |
| `/reg/write` | POST | 写入注册表 |
| `/service/list` | POST | 列出服务 |
| `/service/start-svc` | POST | 启动服务 |
| `/service/stop-svc` | POST | 停止服务 |
| `/task/list` | POST | 列出计划任务 |
| `/task/create` | POST | 创建计划任务 |
| `/task/delete` | POST | 删除计划任务 |

## 网络层 (Network)

| 端点 | 方法 | 说明 |
|------|------|------|
| `/net/scrape` | POST | 网页抓取 |
| `/net/ping` | POST | Ping |
| `/net/port-check` | POST | 端口检测 |
| `/net/connections` | POST | 网络连接 |

## 桌面层 (Desktop)

| 端点 | 方法 | 说明 |
|------|------|------|
| `/clipboard` | GET/POST | 剪贴板读写 |
| `/notification` | POST | Windows 通知 |
| `/lock-screen` | POST | 锁屏 |
| `/event-log` | POST | 事件日志 |

## WebSocket

| 端点 | 说明 |
|------|------|
| `/ws/log/{task_id}` | 单任务日志 |
| `/ws/all` | 全局任务更新 |
| `/ws/audit` | 审计日志实时推送 |
