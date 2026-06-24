#!/bin/bash
# Remote Executor v3.3 全端点测试脚本
# 用法: bash test-all-endpoints.sh

BASE="http://<host>:8765"
PASS=0
FAIL=0

check() {
  local name="$1"
  local cmd="$2"
  local expect="$3"
  echo -n "Testing $name ... "
  result=$(eval "$cmd" 2>&1)
  if echo "$result" | grep -q "$expect"; then
    echo "✅ PASS"
    ((PASS++))
  else
    echo "❌ FAIL"
    echo "  Response: $result"
    ((FAIL++))
  fi
}

echo "=== Remote Executor v3.3 Endpoint Tests ==="
echo ""

# Core
check "health" "curl -s $BASE/health" '"status":"ok"'
check "config" "curl -s $BASE/config" '"log_dir"'
check "service-info" "curl -s $BASE/service/info" '"version"'
check "powershell-sync" "curl -s -X POST $BASE/powershell-sync -H 'Content-Type: application/json' -d '{\"command\":\"Get-Date\",\"timeout\":10}'" '"stdout"'
check "tasks" "curl -s $BASE/tasks" '{'
check "audit" "curl -s '$BASE/audit?limit=1'" '"log"'

# File
check "file-search" "curl -s -X POST $BASE/file/search -H 'Content-Type: application/json' -d '{\"path\":\"D:\\\\PythonProject\",\"pattern\":\"*.py\",\"limit\":1}'" '"matches"'
check "file-write" "curl -s -X POST $BASE/file/write -H 'Content-Type: application/json' -d '{\"path\":\"D:\\\\PythonProject\\uploads\\_test.txt\",\"content\":\"test\"}'" '"Written"'
check "file-read" "curl -s -X POST $BASE/file/read -H 'Content-Type: application/json' -d '{\"path\":\"D:\\\\PythonProject\\uploads\\_test.txt\"}'" '"content"'

# System
check "process-list" "curl -s -X POST $BASE/process/list -H 'Content-Type: application/json' -d '{\"limit\":1}'" '"processes"'
check "service-list" "curl -s -X POST $BASE/service/list -H 'Content-Type: application/json' -d '{\"filter\":\"\"}'" '"services"'
check "reg-read" "curl -s -X POST $BASE/reg/read -H 'Content-Type: application/json' -d '{\"key\":\"HKLM\\\\Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\",\"value_name\":\"ProgramFilesDir\"}'" '"value"'

# Network
check "ping" "curl -s -X POST $BASE/net/ping -H 'Content-Type: application/json' -d '{\"host\":\"127.0.0.1\",\"count\":1}'" '"output"'
check "port-check" "curl -s -X POST $BASE/net/port-check -H 'Content-Type: application/json' -d '{\"host\":\"127.0.0.1\",\"port\":8765}'" '"open"'

# Desktop
check "clipboard-get" "curl -s $BASE/clipboard" '"content"'
check "event-log" "curl -s -X POST $BASE/event-log -H 'Content-Type: application/json' -d '{\"log_name\":\"System\",\"count\":1}'" '"events"'

echo ""
echo "=== Results: $PASS passed, $FAIL failed ==="
