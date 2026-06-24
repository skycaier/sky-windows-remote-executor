---
name: remote-executor-system
description: Windows Remote Executor v3.5 系统功能 - 进程管理、服务管理、注册表、计划任务、系统信息
trigger_keywords: ["进程", "服务", "注册表", "process", "service", "registry", "任务管理器", "kill", "系统信息", "内存", "CPU", "计划任务", "scheduled task"]
---

# Remote Executor 系统层 (v3.5)

**注意**: 此 skill 由关键词触发加载，不要常驻。

## 端点

### 进程管理

#### 列出进程
```
POST /process/list
Content-Type: application/json

{
  "filter": "python",     // 可选，按名称过滤
  "sort_by": "memory",    // memory, cpu, name
  "limit": 30
}
```
返回:
```json
{
  "processes": [
    {"pid": 1234, "name": "python.exe", "cpu": 5.2, "memory_mb": 256}
  ],
  "count": 1
}
```

#### 结束进程
```
POST /process/kill
Content-Type: application/json

{"pid": 1234}           // 按 PID
// 或
{"name": "python"}      // 按名称模糊匹配
```

### 注册表

#### 读取注册表
```
POST /reg/read
Content-Type: application/json

{
  "key": "HKLM\\Software\\Microsoft\\Windows\\CurrentVersion",
  "value_name": "ProgramFilesDir"
}
```

#### 写入注册表
```
POST /reg/write
Content-Type: application/json

{
  "key": "HKCU\\Software\\MyApp",
  "value_name": "Setting",
  "data": "123",
  "reg_type": "REG_SZ"   // REG_SZ, REG_DWORD, REG_QWORD, REG_BINARY, REG_MULTI_SZ
}
```

### Windows 服务

#### 列出服务
```
POST /service/list
Content-Type: application/json

{"filter": ""}   // 可选过滤
```

#### 启动服务
```
POST /service/start-svc
Content-Type: application/json

{"name": "ServiceName"}
```

#### 停止服务
```
POST /service/stop-svc
Content-Type: application/json

{"name": "ServiceName"}
```

### 计划任务

#### 列出计划任务
```
POST /task/list
Content-Type: application/json

{"filter": ""}
```

#### 创建计划任务
```
POST /task/create
Content-Type: application/json

{
  "name": "MyTask",
  "command": "python D:\\script.py",
  "schedule": "DAILY"    // ONCE, DAILY, WEEKLY, MONTHLY
}
```

#### 删除计划任务
```
POST /task/delete
Content-Type: application/json

{"name": "MyTask"}
```

## 使用示例

**查看 Python 进程**:
```bash
curl -s -X POST http://<host>:8765/process/list \
  -H "Content-Type: application/json" \
  -d '{"filter": "python", "sort_by": "memory", "limit": 10}'
```

**结束进程**:
```bash
curl -s -X POST http://<host>:8765/process/kill \
  -H "Content-Type: application/json" \
  -d '{"pid": 1234}'
```

**读取注册表**:
```bash
curl -s -X POST http://<host>:8765/reg/read \
  -H "Content-Type: application/json" \
  -d '{"key": "HKLM\\Software\\Microsoft\\Windows\\CurrentVersion", "value_name": "ProgramFilesDir"}'
```

**列出服务**:
```bash
curl -s -X POST http://<host>:8765/service/list \
  -H "Content-Type: application/json" \
  -d '{"filter": ""}'
```