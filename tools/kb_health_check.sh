#!/bin/sh
# Hourly knowledge-chain health report. Read-only except for the idempotent
# candidate state/dedupe normalisers, which back up before writing.
set -eu

TOOLS=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DATA_HOME=${NOAHSARK_KNOWLEDGE_HOME:-/home/zhsh/workspace/services/noahsark-knowledge}
MIRROR=${NOAHSARK_KB_MIRROR:-/home/zhsh/workspace/services/noahsark-knowledge-service/work/ark-kb}
CANDS=${NOAHSARK_KB_CANDIDATES:-$DATA_HOME/data/candidates.jsonl}
TOKEN=${NOAHSARK_KB_TOKEN:-/home/bszheng/.config/noahsark-knowledge/token}
WS=${NOAHSARK_MULTICA_WORKSPACE:-66f56c0f-69cd-43ef-b7c6-c582889dd600}
MULTICA=${NOAHSARK_MULTICA_BIN:-/usr/local/bin/multica}
IID_FILE=${NOAHSARK_KB_HEALTH_ISSUE_FILE:-$DATA_HOME/data/health-issue-id}
OUT=${NOAHSARK_KB_HEALTH_OUT:-$DATA_HOME/logs/kb-health-latest.md}
STAMP_FILE=${NOAHSARK_KB_HEALTH_STAMP:-$DATA_HOME/data/health-last-summary}
export PYTHONIOENCODING=utf-8
mkdir -p "$(dirname -- "$OUT")"

RC=0
{
  echo "## health $(date '+%Y-%m-%d %H:%M:%S %Z')"
  echo
  echo '### candidate state reconciliation'
  echo '```'
  python3 "$TOOLS/reconcile_candidates.py" --candidates "$CANDS" --apply 2>&1 || RC=1
  echo '```'
  echo
  echo '### dashboard'
  echo '```'
  python3 "$TOOLS/kb_health_dashboard.py" \
    --candidates "$CANDS" \
    --sync-state "$DATA_HOME/data/sync-state.json" \
    --kb-root "$MIRROR" \
    --token-file "$TOKEN" 2>&1 || RC=1
  echo '```'
  echo
  echo '### end-to-end assertions'
  echo '```'
  python3 "$TOOLS/verify_ingest_e2e.py" \
    --candidates "$CANDS" \
    --kb-root "$MIRROR" \
    --token-file "$TOKEN" 2>&1 || RC=1
  echo '```'
  echo
  echo '### duplicate candidates'
  echo '```'
  python3 "$TOOLS/dedupe_candidates.py" --candidates "$CANDS" 2>&1 || RC=1
  echo '```'
  echo
  echo '### issue-state audit (informational)'
  echo '```'
  python3 "$TOOLS/sync_issue_state_v2.py" --candidates "$CANDS" 2>&1 || true
  echo '```'
} > "$OUT" 2>&1

echo "rc=$RC report=$OUT"

TODAY=$(date +%F)
LAST=$(cat "$STAMP_FILE" 2>/dev/null || echo "")
IID=$(cat "$IID_FILE" 2>/dev/null || echo "")

if [ -n "$IID" ] && { [ "$RC" -ne 0 ] || [ "$TODAY" != "$LAST" ]; }; then
  if "$MULTICA" --workspace-id "$WS" issue comment add "$IID" \
       --content-file "$OUT" --allow-external-file >/dev/null 2>&1; then
    echo "posted to $IID"
    printf '%s\n' "$TODAY" > "$STAMP_FILE"
  else
    echo "post failed" >&2
    RC=2
  fi
fi

exit "$RC"
