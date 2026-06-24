# Remote Executor 分层 Skill 架构设计

## 问题

Remote Executor v3.5 有 30+ 端点，全部加载会占用 ~50,000 tokens，严重影响对话效率。

## 解决方案：分层 + 按需加载

将端点按功能分组，核心层始终加载，其他层通过关键词触发。

## Skill 分层

| Skill | 加载方式 | Token 开销 | 端点 |
|-------|---------|-----------|------|
| `remote-executor-core` | **始终加载** | ~2,000 | 任务执行、PowerShell、上传下载、配置、审计、服务管理 |
| `remote-executor-file` | 关键词触发 | ~1,500 | 文件读取、写入、搜索 |
| `remote-executor-system` | 关键词触发 | ~1,500 | 进程、服务、注册表、计划任务 |
| `remote-executor-network` | 关键词触发 | ~1,500 | Ping、端口检测、网页抓取、网络连接 |
| `remote-executor-desktop` | 关键词触发 | ~1,500 | 剪贴板、通知、锁屏、事件日志 |

## 触发关键词

| 关键词 | 加载 Skill |
|--------|-----------|
| 截图、屏幕、OCR | `remote-executor-gui` |
| 搜索文件、查找、读文件、写文件 | `remote-executor-file` |
| 进程、服务、注册表、计划任务 | `remote-executor-system` |
| Ping、端口、网络、抓取网页 | `remote-executor-network` |
| 剪贴板、通知、锁屏、事件日志 | `remote-executor-desktop` |

## 触发机制

在 `remote-executor-core` SKILL.md 中声明：

```markdown
## 动态加载其他层

当用户提到以下关键词时，加载对应 skill：
- "截图" → `skill_view(name="remote-executor-gui")`
- "搜索文件" → `skill_view(name="remote-executor-file")`
```

## Token 节省效果

| 场景 | 方案 | Token |
|------|------|-------|
| 全部加载 | 不分层 | ~50,000 |
| 仅核心 | 分层 | ~2,000 |
| 核心+一层 | 分层按需 | ~3,500 |
| **节省** | | **93%** |

## 实现要点

1. **核心 skill 标记 `always_load: true`**
2. **其他 skill 标记 `trigger_keywords`**
3. **核心 skill 中声明触发规则**
4. **每个 skill 只包含该层端点的精简描述**

## 测试验证

所有 24 个端点测试通过：
- 核心层：健康检查、服务信息、配置、PowerShell、任务管理、审计日志 ✅
- 文件层：列表、读取、写入、搜索 ✅
- 系统层：进程列表、服务列表、注册表读取 ✅
- 网络层：Ping、端口检测、网络连接 ✅
- 桌面层：剪贴板、事件日志 ✅
