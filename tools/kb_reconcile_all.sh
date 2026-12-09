#!/bin/sh
# Canonical approved-candidate reconciliation entrypoint.
# Facts: candidates.jsonl -> ingest worktree -> origin/main -> 8091 mirror -> state files.
set -eu

TOOLS=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DATA_HOME=${NOAHSARK_KNOWLEDGE_HOME:-/home/zhsh/workspace/services/noahsark-knowledge}
MIRROR=${NOAHSARK_KB_MIRROR:-/home/zhsh/workspace/services/noahsark-knowledge-service/work/ark-kb}
WORK=${NOAHSARK_KB_WORK:-$DATA_HOME/work/ark-kb}
CANDS=${NOAHSARK_KB_CANDIDATES:-$DATA_HOME/data/candidates.jsonl}
SYNC=${NOAHSARK_KB_SYNC_SCRIPT:-/home/bszheng/ark-servers/services/knowledge-8091/tools/sync.sh}
export PYTHONIOENCODING=utf-8

LOCK=${NOAHSARK_KB_INGEST_LOCK:-/tmp/noahsark-kb-ingest.lock}
exec 9>"$LOCK"
if ! flock -n 9; then
  echo "another reconcile is running; skip"
  exit 0
fi

RC=0

echo "=== 1) repair mirror ==="
python3 "$TOOLS/repair_mirror.py" --mirror "$MIRROR" --work "$WORK" --apply || RC=1

echo "=== 2) batch ingest ==="
python3 "$TOOLS/ingest_approved_batch.py" --candidates "$CANDS" --kb-root "$WORK" || RC=1

echo "=== 3) sync 8091 mirror ==="
i=1
OK=0
while [ $i -le 3 ]; do
  if [ ! -r "$SYNC" ]; then
    echo "  sync entrypoint missing: $SYNC" >&2
    break
  fi
  OUT=$(sh "$SYNC" 2>&1 | tail -1)
  echo "  attempt $i: $OUT"
  case "$OUT" in
    *'"ok": true'*)
      OK=1
      break
      ;;
  esac
  sleep 5
  i=$((i+1))
done
[ $OK -eq 1 ] || RC=1

echo "=== 4) reconcile candidate states ==="
python3 "$TOOLS/reconcile_candidates.py" --candidates "$CANDS" --apply || RC=1

echo "=== 5) dedupe candidates ==="
python3 "$TOOLS/dedupe_candidates.py" --candidates "$CANDS" --apply || RC=1

# Issue projection is intentionally not part of this write path. The read-only
# sync_issue_state_v2.py / audit_knowledge_project.py tools report orphans to
# the editor and health owner without silently creating or rewriting Issues.
echo "rc=$RC"
exit $RC
