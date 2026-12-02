#!/bin/sh
# 批准后自动入库闭环：修复镜像 -> 批量入库 -> sync -> 对账
# 退出码：0 正常；1 有失败
SVC=/home/zhsh/workspace/services/noahsark-knowledge
SVC2=/home/zhsh/workspace/services/noahsark-knowledge-service
MIRROR=$SVC2/work/ark-kb
WORK=$SVC/work/ark-kb
export PYTHONIOENCODING=utf-8

RC=0

echo "=== 1) repair mirror divergence ==="
python3 "$SVC/tools/repair_mirror.py" --mirror "$MIRROR" --work "$WORK" --apply || RC=1

echo "=== 2) batch ingest ==="
python3 "$SVC/tools/ingest_approved_batch.py" \
  --candidates "$SVC/data/candidates.jsonl" --kb-root "$WORK" || RC=1

echo "=== 3) sync (retry 3x) ==="
i=1
OK=0
while [ $i -le 3 ]; do
  OUT=$(sh "$SVC2/tools/sync.sh" 2>&1 | tail -1)
  echo "  attempt $i: $OUT"
  case "$OUT" in
    *'"ok": true'*) OK=1; break ;;
  esac
  sleep 5
  i=$((i+1))
done
[ $OK -eq 1 ] || RC=1

echo "=== 4) reconcile states ==="
python3 "$SVC/tools/reconcile_candidates.py" --candidates "$SVC/data/candidates.jsonl" --apply || RC=1

echo "=== 5) dedupe candidates ==="
python3 "$SVC/tools/dedupe_candidates.py" --candidates "$SVC/data/candidates.jsonl" --apply || RC=1

echo "rc=$RC"
exit $RC
