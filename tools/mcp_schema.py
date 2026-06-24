# -*- coding: utf-8 -*-
"""MCP tools/list schema array — pure JSON data extracted from main module.

Adding a new MCP tool: just append a dict to MCP_TOOLS below.
The main module reads this list and returns it for tools/list requests.
"""

MCP_TOOLS = [
                {
                    "name": "run_command",
                    "description": "在远程 Windows 电脑上执行 PowerShell / CMD / Python 命令（同步阻塞）。支持指定 shell 类型和超时时间（秒）。\n\n⚠️ 超时限制：最大 600 秒，超过自动截断。若需长时间运行（>120s），强烈建议改用 start_long_task + get_task_status + get_task_log 异步模式，避免 MCP 连接泄漏（CLOSE_WAIT 堆积导致执行器不可用）。\n\n使用示例：\n1. 快速 PowerShell 命令：arguments = {\"command\": \"Get-ChildItem C:\\\\\", \"shell\": \"powershell\", \"timeout\": 30}\n2. CMD 命令：arguments = {\"command\": \"dir\", \"shell\": \"cmd\", \"timeout\": 10}\n3. Python 单行：arguments = {\"command\": \"print('hello')\", \"shell\": \"python\", \"timeout\": 10}\n\n返回结果：stdout、stderr、returncode。超时过长时末尾会追加异步建议。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "command": {"type": "string"},
                            "shell": {"type": "string", "enum": ["powershell", "cmd", "python"]},
                            "timeout": {"type": "integer"},
                            "stdin": {"type": "string", "description": "通过 stdin 管道传入的数据（v3.9 P1#4: 避免 shell 转义问题）"},
                            "cwd": {"type": "string", "description": "工作目录（v3.9 P1#7: 同 client_id 后续命令自动继承）"}
                        }
                    }
                },
                {
                    "name": "fs_read",
                    "description": "读取远程 Windows 电脑上指定路径的文件内容。支持指定文件编码（默认 utf-8），也可用于读取二进制文件（encoding=binary 时返回 base64 编码内容）。\n\n⚠️ 大文件自动降级：文本 > 100KB 或二进制 > 1MB 时，返回 transfer_reference（含 download_url），请用 GET 请求该 URL 获取完整文件流。小文件仍内联返回内容。\n\n使用示例：\n1. 读取文本配置文件：\n   arguments = {\"path\": \"D:\\\\config.ini\", \"encoding\": \"utf-8\"}\n2. 读取二进制图片文件（返回 base64）：\n   arguments = {\"path\": \"D:\\\\screenshot.png\", \"encoding\": \"binary\"}\n\n返回结果：小文件返回内容字符串；大文件返回 {\"type\": \"transfer_reference\", \"download_url\": \"...\", ...}。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "encoding": {"type": "string", "default": "utf-8"}
                        },
                        "required": ["path"]
                    }
                },
                {
                    "name": "fs_write",
                    "description": "向远程 Windows 电脑指定路径写入或追加文件内容。支持文本内容写入、追加模式、.py 文件自动 py_compile 语法检查（v3.9 P2#9: 非阻塞，失败仅警告）。\n\n⚠️ 大文件自动降级：content > 1MB 时，返回 transfer_reference（含 upload_url），请用 POST multipart 将文件上传到该 URL。小文件仍内联写入。\n\n使用示例：\n1. 创建或覆盖文本文件：\n   arguments = {\"path\": \"D:\\\\output.txt\", \"content\": \"Hello from Hermes!\\nLine 2\", \"append\": false}\n2. 追加内容到日志文件：\n   arguments = {\"path\": \"D:\\\\app.log\", \"content\": \"[2026-05-31] New log entry\\n\", \"append\": true}\n\n返回结果：操作成功信息；大文件返回 {\"type\": \"transfer_reference\", \"upload_url\": \"...\", ...}。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "content": {"type": "string", "description": "文件内容（>1MB 时请留空，返回上传引用）"},
                            "append": {"type": "boolean", "default": False}
                        },
                        "required": ["path"]
                    }
                },
                {
                    "name": "fs_diff",
                    "description": "【P2#8】返回文件或 git 仓库的 unified diff。路径在 git 仓库中返回 git diff 输出；文件有 .bak 备份返回与 .bak 的对比；否则返回提示。\\n\\n使用示例：\\n1. Git 仓库 diff：arguments = {\\\"path\\\": \\\"D:\\\\\\\\project\\\"}\\n2. 文件 vs .bak：arguments = {\\\"path\\\": \\\"D:\\\\\\\\project\\\\\\\\main.py\\\"}\\n\\n返回：diff 文本（最大 8000 字符）、method（git/backup）、git_root。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"}
                        },
                        "required": ["path"]
                    }
                },

                {
                    "name": "fs_list",
                    "description": "列出远程 Windows 电脑指定目录下的文件和子目录。支持 glob 模式匹配（如 *.txt、**/*.py）。适用于浏览远程文件系统、查找特定类型文件、监控目录变化等。\n\n使用示例：\n1. 列出 D 盘根目录所有文件和文件夹：\n   arguments = {\"path\": \"D:\\\\\" , \"pattern\": \"*\"}\n2. 递归查找所有 Python 文件：\n   arguments = {\"path\": \"D:\\\\project\", \"pattern\": \"**/*.py\"}\n\n返回结果：包含文件/目录列表，每个条目有 name、path、is_dir、size、mtime 等信息。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string", "default": "."},
                            "pattern": {"type": "string", "default": "*"},
                            "recursive": {"type": "boolean", "default": False, "description": "v3.9 P2#10: 递归搜索子目录"},
                            "max_items": {"type": "integer", "default": 5000, "description": "最大返回条目数"}
                        }
                    }
                },
                {
                    "name": "screenshot",
                    "description": "截取远程 Windows 电脑当前桌面的截图（支持全屏或指定区域）。这是 Claude Computer Use / 远程桌面控制的核心功能，常用于视觉反馈、UI 自动化、远程监控。\n\n使用示例：\n1. 截取全屏并保存到指定路径：\n   arguments = {\"path\": \"D:\\\\screenshots\\\\desktop_20260531.png\"}\n2. 截取后直接获取 base64 图片数据（不保存文件）：\n   arguments = {} （不传 path 参数）\n\n返回结果：包含 success、path、size、message 等信息。如果 path 不指定，则返回 base64 编码的 PNG 图片内容。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string", "description": "可选保存路径，不传则返回 base64 图片"}
                        }
                    }
                },
                {
                    "name": "clipboard",
                    "description": "读取或设置远程 Windows 电脑的剪贴板内容。支持文本的 get/set 操作。适用于在远程电脑和本地之间传递文本数据、自动化复制粘贴操作。\n\n使用示例：\n1. 获取当前剪贴板内容：\n   arguments = {\"action\": \"get\"}\n2. 设置剪贴板内容（供远程应用粘贴）：\n   arguments = {\"action\": \"set\", \"text\": \"这是要复制的文本内容\"}\n\n返回结果：get 时返回当前剪贴板文本；set 时返回操作成功确认。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "enum": ["get", "set"]},
                            "text": {"type": "string"}
                        }
                    }
                },
                {
                    "name": "system_info",
                    "description": "获取远程 Windows 电脑的基本系统信息，包括操作系统类型、主机名、进程 ID、MCP 服务器版本等。适用于远程环境检测、状态监控、兼容性检查。\n\n使用示例：\n   arguments = {} （无参数）\n\n返回结果：包含 os、hostname、pid、version 等字段的 JSON 对象。",
                    "inputSchema": {"type": "object", "properties": {}}
                },
                {
                    "name": "start_long_task",
                    "description": "在远程 Windows 电脑上启动一个异步后台长任务（例如运行耗时的 Python 脚本或数据处理）。任务在后台运行，不会阻塞当前调用。返回 task_id，后续可使用 get_task_status 和 get_task_log 查询进度和输出。适用于长时间运行的 AI 训练、视频渲染、大量文件处理等场景。\n\n使用示例：\n   arguments = {\"script_path\": \"D:\\\\long_running_script.py\", \"args\": [\"--input\", \"bigdata.csv\"], \"python_path\": \"python\"}\n\n返回结果：包含 task_id、status=\"started\" 等信息。任务完成后 status 会变为 \"finished\"。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "script_path": {"type": "string"},
                            "args": {"type": "array", "items": {"type": "string"}},
                            "python_path": {"type": "string"},
                            "notify_on_complete": {"type": "boolean", "default": False, "description": "v3.9 P1#5: 任务完成时通过 WebSocket 自动推送通知"}
                        },
                        "required": ["script_path"]
                    }
                },
                {
                    "name": "get_task_status",
                    "description": "查询之前通过 start_long_task 启动的异步任务的当前状态。返回任务是否正在运行、已完成、错误等信息。常与 start_long_task 和 get_task_log 配合使用，实现远程长时间任务的进度跟踪。\n\n使用示例：\n   arguments = {\"task_id\": \"a1b2c3d4\"}\n\n返回结果：包含 status（starting/running/finished/error/stopped）、start_time、end_time、return_code 等字段。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "task_id": {"type": "string"}
                        },
                        "required": ["task_id"]
                    }
                },
                {
                    "name": "get_task_log",
                    "description": "获取之前启动的异步任务的实时或历史日志输出。支持限制返回行数（max_lines）。适用于监控长时间后台任务的输出、调试错误、查看进度日志。\n\n使用示例：\n   arguments = {\"task_id\": \"a1b2c3d4\", \"max_lines\": 500}\n\n返回结果：包含 log（日志文本）、total_lines 等信息。日志会实时更新直到任务结束。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "task_id": {"type": "string"},
                            "max_lines": {"type": "integer", "default": 200}
                        },
                        "required": ["task_id"]
                    }
                },
                {
                    "name": "run_powershell_long",
                    "description": "在远程 Windows 电脑上执行长时间运行的 PowerShell 命令或脚本（同步阻塞）。默认超时 3000 秒（50 分钟），可自定义超时时间（秒），设置为 0 表示无超时限制。\n\n⚠️ 注意：超时超过 1 小时或设为 0（无限）时，有 MCP 连接泄漏风险（CLOSE_WAIT 堆积），建议改用 start_long_task 异步模式。\n\n使用示例：\n1. 使用默认超时：arguments = {\"command\": \"Get-Process\"}\n2. 自定义超时：arguments = {\"command\": \"...\", \"timeout\": 120}\n3. 无超时限制（谨慎）：arguments = {\"command\": \"...\", \"timeout\": 0}\n\n返回结果：stdout、stderr、returncode。超时过长时末尾会追加异步建议。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "command": {"type": "string"},
                            "timeout": {"type": "integer", "default": 3000}
                        },
                        "required": ["command"]
                    }
                },
                {
                    "name": "upload_file",
                    "description": "上传文件到远程 Windows 电脑的指定路径。\n\n⚠️ 两种模式：\n1. 小文件（≤1MB）：提供 content_base64 参数，内联上传。\n2. 大文件（>1MB）：不传 content_base64，返回 transfer_reference（含 upload_url），用 POST multipart/form-data 将文件上传到该 URL。\n\n使用示例：\n1. 小文件内联：arguments = {\"target_path\": \"D:\\\\uploads\\\\config.ini\", \"content_base64\": \"<base64>\"}\n2. 大文件票据：arguments = {\"target_path\": \"D:\\\\uploads\\\\model.pt\", \"file_size\": 52428800}\n\n返回结果：内联模式返回路径和大小；大文件返回 {\"type\": \"transfer_reference\", \"upload_url\": \"...\", ...}。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "target_path": {"type": "string"},
                            "content_base64": {"type": "string", "description": "小文件 base64（>1MB 时请留空，返回上传引用）"},
                            "filename": {"type": "string"},
                            "file_size": {"type": "integer", "description": "文件大小（bytes），用于大文件票据模式"}
                        },
                        "required": ["target_path"]
                    }
                },
                {
                    "name": "service_restart",
                    "description": "重启远程 Windows 电脑上的指定 Windows 服务。服务会先停止再启动，适用于更新配置后重启服务、恢复异常服务状态等场景。\n\n使用示例：\n   arguments = {\"name\": \"SkyWindowsRemoteExecutor\"}\n\n返回结果：重启操作的确认信息。注意：服务重启可能需要管理员权限，且有短暂中断。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"}
                        },
                        "required": ["name"]
                    }
                },
                {
                    "name": "process_kill",
                    "description": "强制结束远程 Windows 电脑上的指定进程。可通过 PID（进程 ID）或进程名称匹配。适用于终止僵尸进程、释放资源、强制关闭无响应程序。\n\n使用示例：\n1. 按 PID 结束：arguments = {\"pid\": 1234}\n2. 按名称结束所有匹配进程：arguments = {\"name\": \"notepad.exe\"}\n\n返回结果：操作结果确认。使用名称时会结束所有匹配的进程实例，请谨慎操作。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "pid": {"type": "integer"},
                            "name": {"type": "string"}
                        }
                    }
                },
                {
                    "name": "get_audit_log",
                    "description": "获取远程执行器的操作审计日志。返回最近的操作记录（运行脚本、文件操作、配置修改等）。支持限制返回条数。适用于审计远程操作历史、排查问题、监控使用情况。\n\n使用示例：\n   arguments = {\"limit\": 50}\n\n返回结果：包含 log 数组，每条记录有 id、time、action、detail、source 等字段。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "limit": {"type": "integer", "default": 100}
                        }
                    }
                },
                {
                    "name": "stop_task",
                    "description": "停止指定的异步后台任务（对应 REST /stop/{task_id}）。适用于取消正在运行的长时间任务，释放资源。\n\n使用示例：\n   arguments = {\"task_id\": \"a1b2c3d4\"}\n\n返回结果：停止结果确认。如果任务不存在或已结束，会返回相应提示。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "task_id": {"type": "string"}
                        },
                        "required": ["task_id"]
                    }
                },
                {
                    "name": "list_tasks",
                    "description": "列出远程执行器当前所有任务（包括运行中、已完成、错误等）。对应 REST /tasks。适用于监控所有后台任务状态。\n\n使用示例：\n   arguments = {} （无参数）\n\n返回结果：包含所有任务的字典，key 为 task_id，value 为任务详情。",
                    "inputSchema": {"type": "object", "properties": {}}
                },
                {
                    "name": "clear_finished_tasks",
                    "description": "清理所有已完成、错误或已停止的任务记录。释放内存，对应 REST /tasks/clear-finished。\n\n使用示例：\n   arguments = {} （无参数）\n\n返回结果：清理数量和结果确认。",
                    "inputSchema": {"type": "object", "properties": {}}
                },
                {
                    "name": "service_list",
                    "description": "列出远程 Windows 电脑上的 Windows 服务（可按名称过滤）。对应 REST /service/list。适用于远程服务状态监控和管理。\n\n使用示例：\n   arguments = {\"filter\": \"Remote*\"} （可选过滤）\n\n返回结果：服务列表，包含 name、display_name、status。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "filter": {"type": "string", "default": ""}
                        }
                    }
                },
                {
                    "name": "service_start",
                    "description": "启动指定的 Windows 服务。对应 REST /service/start-svc。\n\n使用示例：\n   arguments = {\"name\": \"SkyWindowsRemoteExecutor\"}\n\n返回结果：启动结果确认。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"}
                        },
                        "required": ["name"]
                    }
                },
                {
                    "name": "service_stop",
                    "description": "停止指定的 Windows 服务。对应 REST /service/stop-svc。\n\n使用示例：\n   arguments = {\"name\": \"SkyWindowsRemoteExecutor\"}\n\n返回结果：停止结果确认。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"}
                        },
                        "required": ["name"]
                    }
                },
                {
                    "name": "get_service_info",
                    "description": "获取远程执行器服务的详细信息（版本、PID、任务数、日志配置等）。对应 REST /service/info。\n\n使用示例：\n   arguments = {} （无参数）\n\n返回结果：包含 version、pid、uptime、total_tasks 等信息。",
                    "inputSchema": {"type": "object", "properties": {}}
                },
                {
                    "name": "set_autostart",
                    "description": "设置远程执行器服务的开机自启状态（enable=true/false）。对应 REST /service/autostart。\n\n使用示例：\n   arguments = {\"enable\": true}\n\n返回结果：设置结果确认。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "enable": {"type": "boolean"}
                        },
                        "required": ["enable"]
                    }
                },
                {
                    "name": "health_check",
                    "description": "执行器健康检查，返回当前状态和基本信息。适合监控脚本或 agent 定期探活。\n\n使用示例：\n   arguments = {} （无参数）\n\n返回结果：{\"status\": \"ok\", \"service\": \"...\", \"tasks\": n}",
                    "inputSchema": {"type": "object", "properties": {}}
                },
                {
                    "name": "get_config",
                    "description": "读取远程执行器的当前配置（日志目录、保留天数等）。对应 REST /config。\n\n使用示例：\n   arguments = {} （无参数）\n\n返回结果：当前配置对象。",
                    "inputSchema": {"type": "object", "properties": {}}
                },
                {
                    "name": "update_config",
                    "description": "更新远程执行器配置（日志目录、保留天数）。对应 REST /config POST。\n\n使用示例：\n   arguments = {\"log_retention_days\": 14, \"log_dir\": \"D:\\\\logs\"}\n\n返回结果：更新结果和变更内容。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "log_dir": {"type": "string"},
                            "log_retention_days": {"type": "integer"}
                        }
                    }
                },
                {
                    "name": "cleanup_logs",
                    "description": "立即清理超过保留天数的旧日志文件。对应 REST /config/cleanup-now。\n\n使用示例：\n   arguments = {} （无参数）\n\n返回结果：清理数量确认。",
                    "inputSchema": {"type": "object", "properties": {}}
                },
                {
                    "name": "download_file",
                    "description": "下载远程文件内容。\n\n⚠️ 两种模式：\n1. 小文件（≤1MB）：返回内联 base64 内容。\n2. 大文件（>1MB）：返回 transfer_reference（含 download_url），用 GET 请求该 URL 获取流式文件。\n\n使用示例：\n   arguments = {\"path\": \"D:\\\\backup.zip\"}\n\n返回结果：小文件返回 base64；大文件返回 {\"type\": \"transfer_reference\", \"download_url\": \"...\", ...}。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"}
                        },
                        "required": ["path"]
                    }
                },
                {
                    "name": "batch_upload",
                    "description": "批量上传多个文件。每个文件可独立选择内联模式（提供 content_base64，≤1MB）或票据模式（不提供 content_base64，返回 upload_url）。\n\n使用示例：\n   arguments = {\"files\": [{\"target_path\": \"D:\\\\a.txt\", \"content_base64\": \"...\"}, {\"target_path\": \"D:\\\\b.zip\", \"file_size\": 10485760}]}\n\n返回结果：每个文件的上传结果数组，内联模式含 \"mode\":\"inline\"，票据模式含 \"mode\":\"transfer_reference\" 和 \"upload_url\"。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "files": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "target_path": {"type": "string"},
                                        "content_base64": {"type": "string", "description": "小文件 base64（>1MB 时请留空）"},
                                        "filename": {"type": "string"},
                                        "file_size": {"type": "integer"}
                                    },
                                    "required": ["target_path"]
                                }
                            }
                        },
                        "required": ["files"]
                    }
                },
                {
                    "name": "batch_download",
                    "description": "下载远程电脑上的多个文件，打包为单个 zip 压缩包并返回 transfer_reference（含 download_url）。请用 GET 请求 download_url 获取 zip 文件流（单次使用，5 分钟过期）。每个文件在 zip 中保持相对路径结构，同名文件自动去重。\n\n💡 上传建议：如需批量上传文件/文件夹到远程电脑，请先在本地压缩为 zip，然后使用 upload_file 工具上传即可。\n\n使用示例：\n   arguments = {\"paths\": [\"D:\\\\doc\\\\report.pdf\", \"D:\\\\doc\\\\images\\\\photo.png\"]}\n\n返回结果：transfer_reference 中含 download_url、file_size、file_name、file_count（成功打包的文件数）、errors（失败文件列表）。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "paths": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "要打包的远程文件绝对路径列表（至少一个）"
                            }
                        },
                        "required": ["paths"]
                    }
                },
                {
                    "name": "download_folder",
                    "description": "下载远程电脑上的整个文件夹，打包为 zip 压缩包并返回 transfer_reference（含 download_url）。请用 GET 请求 download_url 获取 zip 文件流（单次使用，5 分钟过期）。支持 glob 模式匹配和递归搜索。\n\n💡 上传建议：如需批量上传文件/文件夹到远程电脑，请先在本地压缩为 zip，然后使用 upload_file 工具上传即可。\n\n使用示例：\n1. 下载整个 src 目录（含子目录）：\n   arguments = {\"path\": \"D:\\\\project\\\\src\"}\n2. 仅下载 Python 文件：\n   arguments = {\"path\": \"D:\\\\project\\\\src\", \"pattern\": \"*.py\", \"recursive\": true}\n3. 仅下载根目录文件（不递归）：\n   arguments = {\"path\": \"D:\\\\project\", \"pattern\": \"*.txt\", \"recursive\": false}\n\n返回结果：transfer_reference 中含 download_url、file_size、file_name、file_count、pattern、recursive。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string", "description": "要打包的远程文件夹绝对路径"},
                            "pattern": {"type": "string", "default": "*", "description": "文件匹配模式（glob 风格，支持通配符）"},
                            "recursive": {"type": "boolean", "default": True, "description": "是否递归搜索子目录"}
                        },
                        "required": ["path"]
                    }
                },
                {
                    "name": "process_list",
                    "description": "列出远程 Windows 电脑上的进程（支持过滤和排序）。对应 REST /process/list。\n\n使用示例：\n   arguments = {\"filter\": \"python\", \"sort_by\": \"memory\", \"limit\": 20}\n\n返回结果：进程列表，包含 pid、name、cpu、memory_mb。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "filter": {"type": "string", "default": ""},
                            "sort_by": {"type": "string", "default": "memory"},
                            "limit": {"type": "integer", "default": 30}
                        }
                    }
                },
                {
                    "name": "reg_read",
                    "description": "读取 Windows 注册表值。对应 REST /reg/read。适用于远程读取系统配置、软件设置等。\n\n使用示例：\n   arguments = {\"key\": \"HKLM\\\\SOFTWARE\\\\Microsoft\\\\Windows\\\\CurrentVersion\", \"value_name\": \"ProgramFilesDir\"}\n\n返回结果：value 和 type。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "key": {"type": "string"},
                            "value_name": {"type": "string"}
                        },
                        "required": ["key", "value_name"]
                    }
                },
                {
                    "name": "reg_write",
                    "description": "写入 Windows 注册表值。对应 REST /reg/write。谨慎使用。\n\n使用示例：\n   arguments = {\"key\": \"HKCU\\\\Environment\", \"value_name\": \"MY_VAR\", \"data\": \"value123\", \"reg_type\": \"REG_SZ\"}\n\n返回结果：写入结果确认。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "key": {"type": "string"},
                            "value_name": {"type": "string"},
                            "data": {"type": "string"},
                            "reg_type": {"type": "string", "default": "REG_SZ"}
                        },
                        "required": ["key", "value_name", "data"]
                    }
                },
                {
                    "name": "scheduled_task_list",
                    "description": "列出远程 Windows 的计划任务。对应 REST /task/list。\n\n使用示例：\n   arguments = {\"filter\": \"Remote*\"}\n\n返回结果：计划任务列表。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "filter": {"type": "string", "default": ""}
                        }
                    }
                },
                {
                    "name": "create_scheduled_task",
                    "description": "创建 Windows 计划任务。对应 REST /task/create。\n\n使用示例：\n   arguments = {\"name\": \"DailyBackup\", \"command\": \"powershell.exe -File D:\\\\backup.ps1\", \"schedule\": \"DAILY\"}\n\n返回结果：创建结果。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "command": {"type": "string"},
                            "schedule": {"type": "string"}
                        },
                        "required": ["name", "command", "schedule"]
                    }
                },
                {
                    "name": "delete_scheduled_task",
                    "description": "删除 Windows 计划任务。对应 REST /task/delete。\n\n使用示例：\n   arguments = {\"name\": \"DailyBackup\"}\n\n返回结果：删除结果。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"}
                        },
                        "required": ["name"]
                    }
                },
                {
                    "name": "net_ping",
                    "description": "Ping 远程主机或本地网络设备。对应 REST /net/ping。\n\n使用示例：\n   arguments = {\"host\": \"8.8.8.8\", \"count\": 4}\n\n返回结果：ping 输出和 returncode。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "host": {"type": "string"},
                            "count": {"type": "integer", "default": 4}
                        },
                        "required": ["host"]
                    }
                },
                {
                    "name": "net_port_check",
                    "description": "检查远程主机端口是否开放。对应 REST /net/port-check。\n\n使用示例：\n   arguments = {\"host\": \"192.168.1.100\", \"port\": 3389}\n\n返回结果：{\"open\": true/false, \"code\": ...}",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "host": {"type": "string"},
                            "port": {"type": "integer"}
                        },
                        "required": ["host", "port"]
                    }
                },
                {
                    "name": "net_connections",
                    "description": "列出远程 Windows 的网络连接。对应 REST /net/connections。\n\n使用示例：\n   arguments = {\"filter\": \"ESTABLISHED\", \"limit\": 20}\n\n返回结果：网络连接列表。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "filter": {"type": "string", "default": ""},
                            "limit": {"type": "integer", "default": 50}
                        }
                    }
                },
                {
                    "name": "send_notification",
                    "description": "在远程 Windows 弹出 Toast 通知。对应 REST /notification。适用于远程提醒。\n\n使用示例：\n   arguments = {\"title\": \"任务完成\", \"message\": \"远程处理已结束\"}\n\n返回结果：发送确认。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string", "default": "Remote Executor"},
                            "message": {"type": "string"}
                        },
                        "required": ["message"]
                    }
                },
                {
                    "name": "lock_screen",
                    "description": "锁定远程 Windows 工作站（锁屏）。对应 REST /lock-screen。\n\n使用示例：\n   arguments = {} （无参数）\n\n返回结果：锁屏确认。",
                    "inputSchema": {"type": "object", "properties": {}}
                },
                {
                    "name": "get_event_log",
                    "description": "查询远程 Windows 事件日志。对应 REST /event-log。适用于远程故障排查。\n\n使用示例：\n   arguments = {\"log_name\": \"System\", \"count\": 50, \"level\": \"error\"}\n\n返回结果：事件列表。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "log_name": {"type": "string", "default": "System"},
                            "count": {"type": "integer", "default": 20},
                            "level": {"type": "string", "default": ""}
                        }
                    }
                },
                {
                    "name": "patch_file",
                    "description": "【P0 最高优先级】远程文件精确 patch 工具。彻底解决原先 download→本地改→upload 的三步痛苦流程。\n支持多行上下文替换、自动 .bak 备份、.py 自动 py_compile 语法检查（失败拒绝写入）。\n使用示例：\n   arguments = {\n     \"path\": \"D:\\\\project\\\\main.py\",\n     \"old_string\": \"def old_func():\\n    pass\\n\",\n     \"new_string\": \"def new_func():\\n    return 42\\n\",\n     \"backup\": true\n   }\n返回结果包含 diff_preview 和 syntax_checked 状态。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "old_string": {"type": "string"},
                            "new_string": {"type": "string"},
                            "backup": {"type": "boolean", "default": True},
                            "encoding": {"type": "string", "default": "utf-8"}
                        },
                        "required": ["path", "old_string", "new_string"]
                    }
                },
                {
                    "name": "content_search",
                    "description": "【P0】远程内容搜索（ripgrep 优先 + Python 回退）。替代低效 dir/findstr。\n支持正则、glob 过滤、递归、上下文行。推荐先安装 ripgrep 获得极致速度。\n使用示例：\n   arguments = {\"pattern\": \"def .*patch\", \"path\": \"D:\\\\project\", \"file_glob\": \"*.py\", \"max_results\": 30}\n返回匹配文件+行号+内容片段。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "pattern": {"type": "string"},
                            "path": {"type": "string", "default": "."},
                            "file_glob": {"type": "string", "default": "*"},
                            "recursive": {"type": "boolean", "default": True},
                            "max_results": {"type": "integer", "default": 50},
                            "context_lines": {"type": "integer", "default": 1}
                        },
                        "required": ["pattern"]
                    }
                },
                {
                    "name": "git_commit",
                    "description": "【P0】Git 提交专用工具。彻底解决中文 commit message + 冒号/引号在 cmd/powershell 下解析失败的问题。\n内部使用临时 UTF-8 message 文件 + git commit -F 方式提交。\n使用示例：\n   arguments = {\"message\": \"fix: 远程 patch 工具 v3.9\\n\\n- 支持模糊替换+语法检查\", \"repo_path\": \"D:\\\\code\\\\myrepo\"}\n返回 success、stdout/stderr。",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "message": {"type": "string"},
                            "repo_path": {"type": "string"}
                        },
                        "required": ["message"]
                    }
                }
            ]

