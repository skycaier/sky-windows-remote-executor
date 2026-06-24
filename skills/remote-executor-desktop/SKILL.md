---
name: remote-executor-desktop
description: Windows Remote Executor v3.5 桌面功能 - 剪贴板、通知、锁屏、事件日志
trigger_keywords: ["剪贴板", "clipboard", "通知", "notification", "锁屏", "lock", "事件日志", "event log", "系统日志"]
---

# Remote Executor 桌面层 (v3.5)

**注意**: 此 skill 由关键词触发加载，不要常驻。

## 端点

### 剪贴板

#### 读取剪贴板
```
GET /clipboard
```
返回:
```json
{"content": "剪贴板内容"}
```

#### 设置剪贴板
```
POST /clipboard
Content-Type: application/json

{"text": "要设置的内容"}
```

### 通知

#### 发送 Windows 通知
```
POST /notification
Content-Type: application/json

{
  "title": "Remote Executor",
  "message": "任务已完成！"
}
```

### 锁屏

#### 锁定工作站
```
POST /lock-screen
```
返回:
```json
{"message": "Screen locked"}
```

### 事件日志

#### 查询 Windows 事件日志
```
POST /event-log
Content-Type: application/json

{
  "log_name": "System",    // System, Application, Security
  "count": 20,
  "level": "error"         // critical, error, warning, information, verbose
}
```
返回:
```json
{
  "events": [
    {"time": "2024-01-01T00:00:00", "id": 1000, "level": "Error", "provider": "Service", "message": "..."}
  ],
  "count": 1,
  "log_name": "System"
}
```

## 使用示例

**读取剪贴板**:
```bash
curl -s http://<host>:8765/clipboard
```

**设置剪贴板**:
```bash
curl -s -X POST http://<host>:8765/clipboard \
  -H "Content-Type: application/json" \
  -d '{"text": "Hello from Remote Executor"}'
```

**发送通知**:
```bash
curl -s -X POST http://<host>:8765/notification \
  -H "Content-Type: application/json" \
  -d '{"title": "测试", "message": "这是一条测试通知"}'
```

**查询系统错误日志**:
```bash
curl -s -X POST http://<host>:8765/event-log \
  -H "Content-Type: application/json" \
  -d '{"log_name": "System", "count": 10, "level": "error"}'
```