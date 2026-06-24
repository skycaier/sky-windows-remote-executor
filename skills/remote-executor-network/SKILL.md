---
name: remote-executor-network
description: Windows Remote Executor v3.5 网络工具 - Ping、端口检测、网页抓取、网络连接
trigger_keywords: ["ping", "端口", "port", "网络", "network", "连接", "connection", "抓取", "scrape", "网页", "curl"]
---

# Remote Executor 网络层 (v3.5)

**注意**: 此 skill 由关键词触发加载，不要常驻。

## 端点

### 网页抓取
```
POST /net/scrape
Content-Type: application/json

{"url": "https://example.com"}
```
返回:
```json
{"url": "https://example.com", "content": "HTML内容...", "size": 5000, "truncated": false}
```
- 限制 1MB，返回内容限制 50KB

### Ping
```
POST /net/ping
Content-Type: application/json

{
  "host": "192.168.1.1",
  "count": 4
}
```
返回:
```json
{"host": "192.168.1.1", "count": 4, "output": "...", "returncode": 0}
```

### 端口检测
```
POST /net/port-check
Content-Type: application/json

{
  "host": "<host>",
  "port": 8765,
  "timeout": 5.0
}
```
返回:
```json
{"host": "<host>", "port": 8765, "open": true, "code": 0}
```

### 网络连接
```
POST /net/connections
Content-Type: application/json

{
  "filter": "8765",    // 可选过滤
  "limit": 50
}
```
返回:
```json
{
  "connections": [
    {"local": "0.0.0.0:8765", "remote": "0.0.0.0:0", "state": "Listen", "pid": 1234}
  ],
  "count": 1
}
```

## 使用示例

**Ping 测试**:
```bash
curl -s -X POST http://<host>:8765/net/ping \
  -H "Content-Type: application/json" \
  -d '{"host": "baidu.com", "count": 4}'
```

**检测端口**:
```bash
curl -s -X POST http://<host>:8765/net/port-check \
  -H "Content-Type: application/json" \
  -d '{"host": "<host>", "port": 8765}'
```

**抓取网页**:
```bash
curl -s -X POST http://<host>:8765/net/scrape \
  -H "Content-Type: application/json" \
  -d '{"url": "https://www.baidu.com"}'
```

**查看网络连接**:
```bash
curl -s -X POST http://<host>:8765/net/connections \
  -H "Content-Type: application/json" \
  -d '{"filter": "", "limit": 20}'
```