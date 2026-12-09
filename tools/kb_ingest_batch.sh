#!/bin/sh
# Manual one-shot approved-candidate ingest. The periodic timer uses
# kb_reconcile_all.sh so mirror repair, ingest, sync and state checks share one lock.
set -eu

TOOLS=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DATA_HOME=${NOAHSARK_KNOWLEDGE_HOME:-/home/zhsh/workspace/services/noahsark-knowledge}
MIRROR=${NOAHSARK_KB_MIRROR:-/home/zhsh/workspace/services/noahsark-knowledge-service/work/ark-kb}
WORK=${NOAHSARK_KB_WORK:-$DATA_HOME/work/ark-kb}
CANDS=${NOAHSARK_KB_CANDIDATES:-$DATA_HOME/data/candidates.jsonl}
SYNC=${NOAHSARK_KB_SYNC_SCRIPT:-/home/bszheng/ark-servers/services/knowledge-8091/tools/sync.sh}
export PYTHONIOENCODING=utf-8

RC=0

echo "=== 1) repair mirror divergence ==="
python3 "$TOOLS/repair_mirror.py" --mirror "$MIRROR" --work "$WORK" --apply || RC=1

echo "=== 2) batch ingest ==="
python3 "$TOOLS/ingest_approved_batch.py" --candidates "$CANDS" --kb-root "$WORK" || RC=1

echo "=== 3) sync 8091 mirror ==="
if [ -r "$SYNC" ]; then
  sh "$SYNC" || RC=1
else
  echo "sync entrypoint missing: $SYNC" >&2
  RC=1
fi

echo "=== 4) reconcile states ==="
python3 "$TOOLS/reconcile_candidates.py" --candidates "$CANDS" --apply || RC=1

echo "=== 5) dedupe candidates ==="
python3 "$TOOLS/dedupe_candidates.py" --candidates "$CANDS" --apply || RC=1

echo "rc=$RC"
exit $RC
