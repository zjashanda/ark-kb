#!/bin/sh
# 知识链路健康巡检：看板 + 端到端断言 + 去重检查
# 退出码：0 正常；1 有异常；2 运行环境错误
SVC=/home/zhsh/workspace/services/noahsark-knowledge
SVC2=/home/zhsh/workspace/services/noahsark-knowledge-service
WS=66f56c0f-69cd-43ef-b7c6-c582889dd600
IID_FILE=$SVC/data/health-issue-id
OUT=$SVC/logs/kb-health-latest.md
STAMP_FILE=$SVC/data/health-last-summary
export PYTHONIOENCODING=utf-8
mkdir -p "$SVC/logs"

RC=0
{
  echo "## 巡检 $(date '+%Y-%m-%d %H:%M:%S %Z')"
  echo
  echo '### 候选状态对账（自愈）'
  echo '```'
  python3 "$SVC/tools/reconcile_candidates.py" \
    --candidates "$SVC/data/candidates.jsonl" --apply 2>&1 || RC=1
  echo '```'
  echo
  echo '### 健康看板'
  echo '```'
  python3 "$SVC/tools/kb_health_dashboard.py" \
    --candidates "$SVC/data/candidates.jsonl" \
    --sync-state "$SVC/data/sync-state.json" \
    --kb-root "$SVC2/work/ark-kb" \
    --token-file "$SVC/config/token" 2>&1 || RC=1
  echo '```'
  echo
  echo '### 端到端断言'
  echo '```'
  python3 "$SVC/tools/verify_ingest_e2e.py" \
    --candidates "$SVC/data/candidates.jsonl" \
    --kb-root "$SVC2/work/ark-kb" \
    --token-file "$SVC/config/token" 2>&1 || RC=1
  echo '```'
  echo
  echo '### 去重状态'
  echo '```'
  python3 "$SVC/tools/dedupe_candidates.py" \
    --candidates "$SVC/data/candidates.jsonl" 2>&1 || RC=1
  echo '```'
} > "$OUT" 2>&1

echo "rc=$RC report=$OUT"

TODAY=$(date +%F)
LAST=$(cat "$STAMP_FILE" 2>/dev/null || echo "")
IID=$(cat "$IID_FILE" 2>/dev/null || echo "")

if [ -n "$IID" ] && { [ "$RC" -ne 0 ] || [ "$TODAY" != "$LAST" ]; }; then
  if /usr/local/bin/multica --workspace-id "$WS" issue comment add "$IID" \
       --content-file "$OUT" --allow-external-file >/dev/null 2>&1; then
    echo "posted to $IID"
    printf '%s\n' "$TODAY" > "$STAMP_FILE"
  else
    echo "post failed" >&2
    RC=2
  fi
fi

exit "$RC"
