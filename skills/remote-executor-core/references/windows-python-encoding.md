# Windows Python 文件编码问题与修复

## 问题现象

Windows 中文系统中，Python 文件里的中文字符串在运行时显示为乱码：

```python
# 代码中写的是
_add_audit("执行PS命令", ...)

# 实际运行时变成
_add_audit("鎵цPS鍛戒护", ...)
```

## 根本原因

| 环节 | 编码 | 结果 |
|------|------|------|
| 写代码 | UTF-8 | 正确的中文字符 |
| 文件保存 | UTF-8 | UTF-8 字节序列 |
| Python 读取 | GBK (Windows默认) | 乱码 |

Windows 中文系统默认使用 GBK/GB2312 编码，Python 解释器在没有编码声明时可能使用系统默认编码读取文件。

## 修复方案

### 方案1: 文件头加编码声明（推荐）

```python
# -*- coding: utf-8 -*-
# 必须在文件第一行
```

然后确保 Python 启动时 UTF-8 环境：
```powershell
$env:PYTHONIOENCODING="utf-8"
python script.py
```

### 方案2: 使用 Python 3.7+ UTF-8 模式

```powershell
python -X utf8 script.py
```

或设置环境变量：
```powershell
[Environment]::SetEnvironmentVariable("PYTHONUTF8", "1", "Machine")
```

### 方案3: 英文标识符（最稳定）

```python
# 代码中用英文
_add_audit("run_powershell", ...)

# 显示层映射中文
ACTION_MAP = {
    "run_powershell": "执行PS命令",
    "search_file": "搜索文件",
}
```

## 修复操作流程

1. **备份原文件**
   ```powershell
   Copy-Item script.py script_backup.py
   ```

2. **添加编码声明**
   ```powershell
   $content = Get-Content script.py -Raw -Encoding UTF8
   $newContent = "# -*- coding: utf-8 -*-`n" + $content
   Set-Content script.py $newContent -Encoding UTF8
   ```

3. **验证中文显示**
   ```powershell
   Select-String script.py -Pattern "_add_audit" | Select-Object -First 5
   ```

4. **重启服务**
   ```
   POST /service/restart
   ```

5. **测试审计日志**
   ```
   GET /audit?limit=5
   ```

## 长期建议

- 所有 Python 文件第一行加 `# -*- coding: utf-8 -*-`
- 启动脚本设置 `$env:PYTHONIOENCODING="utf-8"`
- 审计日志等持久化数据用英文标识符，显示层做本地化映射
