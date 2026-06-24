# Windows Remote Executor v3.5 完整端点映射

基于 `windows_remote_executor.py` 代码分析

## 核心端点 (Core - 始终加载)

| 端点 | 方法 | 请求体 | 响应 |
|------|------|--------|------|
| `/health` | GET | - | `{"status":"ok","service":"...","tasks":N}` |
| `/config` | GET | - | `{"log_dir":"...","log_retention_days":7,"upload_dir":"..."}` |
| `/config` | POST | `{"log_dir":"...","log_retention_days":7}` | `{"message":"...","changed":[]}` |
| `/config/cleanup-now` | POST | - | `{"message":"...","retention_days":7}` |
| `/run` | POST | `{"script_path":"...","args":[],"cwd":"...","python_path":null}` | `{"task_id":"...","status":"started","log_file":"..."}` |
| `/run-sync` | POST | `{"script_path":"...","args":[],"cwd":"...","timeout":30,"python_path":null}` | `{"stdout":"...","stderr":"...","returncode":0}` |
| `/stop/{task_id}` | POST | - | `{"message":"...","task_id":"..."}` |
| `/status/{task_id}` | GET | - | 任务详情对象 |
| `/log/{task_id}` | GET | `?max_lines=200` | `{"log":"...","total_lines":N}` |
| `/tasks` | GET | - | 所有任务字典 |
| `/tasks/clear-finished` | POST | - | `{"message":"...","removed":[]}` |
| `/powershell` | POST | `{"command":"...","timeout":60}` | `{"task_id":"...","status":"started","log_file":"..."}` |
| `/powershell-sync` | POST | `{"command":"...","timeout":60}` | `{"stdout":"...","stderr":"...","returncode":0}` |
| `/upload` | POST | multipart: `file` + `target_path` | `{"message":"...","path":"...","size":N}` |
| `/batch/upload` | POST | multipart: `files[]` + `target_dir` | `{"results":[],"total":N,"success":N}` |
| `/download` | POST | `{"path":"..."}` | 文件流 |
| `/list` | POST | `{"path":"...","pattern":"*"}` | `{"path":"...","pattern":"*","files":[],"count":N}` |
| `/audit` | GET | `?limit=100` | `{"log":[],"total":N}` |
| `/service/restart` | POST | - | `{"message":"...","method":"..."}` |
| `/service/stop` | POST | - | `{"message":"..."}` |
| `/service/autostart` | GET | - | `{"enabled":true,"task_name":"..."}` |
| `/service/autostart` | POST | `?enable=true` | `{"message":"..."}` |
| `/service/info` | GET | - | `{"version":"3.5","pid":N,...}` |

## 文件端点 (File - 按需加载)

| 端点 | 方法 | 请求体 | 响应 |
|------|------|--------|------|
| `/file/read` | POST | `{"path":"...","encoding":"utf-8"}` | `{"content":"...","encoding":"...","size":N,"truncated":false}` |
| `/file/write` | POST | `{"path":"...","content":"...","encoding":"utf-8","append":false}` | `{"message":"...","path":"...","size":N}` |
| `/file/search` | POST | `{"pattern":"*.py","path":".","recursive":true,"limit":50}` | `{"pattern":"...","path":"...","matches":[],"count":N}` |

## 系统端点 (System - 按需加载)

| 端点 | 方法 | 请求体 | 响应 |
|------|------|--------|------|
| `/process/list` | POST | `{"filter":"","sort_by":"memory","limit":30}` | `{"processes":[],"count":N}` |
| `/process/kill` | POST | `{"pid":0,"name":""}` | `{"message":"...","pid":N}` |
| `/reg/read` | POST | `{"key":"HKLM\\...","value_name":"..."}` | `{"value":"...","type":N,"key":"..."}` |
| `/reg/write` | POST | `{"key":"...","value_name":"...","data":"...","reg_type":"REG_SZ"}` | `{"message":"...","key":"..."}` |
| `/service/list` | POST | `{"filter":""}` | `{"services":[],"count":N}` |
| `/service/start-svc` | POST | `{"name":"..."}` | `{"message":"...","output":"..."}` |
| `/service/stop-svc` | POST | `{"name":"..."}` | `{"message":"...","output":"..."}` |
| `/task/list` | POST | `{"filter":""}` | `{"tasks":[],"count":N}` |
| `/task/create` | POST | `{"name":"...","command":"...","schedule":"DAILY"}` | `{"message":"...","schedule":"..."}` |
| `/task/delete` | POST | `{"name":"..."}` | `{"message":"..."}` |

## 网络端点 (Network - 按需加载)

| 端点 | 方法 | 请求体 | 响应 |
|------|------|--------|------|
| `/net/scrape` | POST | `{"url":"https://..."}` | `{"url":"...","content":"...","size":N,"truncated":false}` |
| `/net/ping` | POST | `{"host":"...","count":4}` | `{"host":"...","count":N,"output":"...","returncode":N}` |
| `/net/port-check` | POST | `{"host":"...","port":80,"timeout":5.0}` | `{"host":"...","port":N,"open":true,"code":N}` |
| `/net/connections` | POST | `{"filter":"","limit":50}` | `{"connections":[],"count":N}` |

## 桌面端点 (Desktop - 按需加载)

| 端点 | 方法 | 请求体 | 响应 |
|------|------|--------|------|
| `/clipboard` | GET | - | `{"content":"..."}` |
| `/clipboard` | POST | `{"text":"..."}` | `{"message":"...","length":N}` |
| `/notification` | POST | `{"title":"...","message":"..."}` | `{"message":"...","title":"..."}` |
| `/lock-screen` | POST | - | `{"message":"Screen locked"}` |
| `/event-log` | POST | `{"log_name":"System","count":20,"level":""}` | `{"events":[],"count":N,"log_name":"..."}` |

## WebSocket 端点

| 端点 | 用途 | 消息 |
|------|------|------|
| `/ws/log/{task_id}` | 单任务日志实时推送 | 发送 `"ping"` 接收 `"pong"` |
| `/ws/all` | 全局任务更新 | 同上 |
| `/ws/audit` | 审计日志实时推送 | 同上 |
