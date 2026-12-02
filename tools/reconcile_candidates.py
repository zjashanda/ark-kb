"""候选状态对账：把「已批准且条目确实可取」的候选推进到 ACTIVE。

解决的假成功：入库了但候选状态停在 MIKA_APPROVED，看板会把已入库的分母算错，
巡检也可能重复处理同一条。

默认 dry-run，--apply 写盘并备份。
"""

import argparse
import json
import shutil
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

TYPES = {"knowledge", "method", "run", "bug"}
BASE = "http://127.0.0.1:8091"


def approved(row):
    st = (row.get("state") or row.get("status") or "").upper()
    if st in ("MIKA_APPROVED", "APPROVED", "ACTIVE"):
        return True
    return any(str(d.get("decision", "")).lower() in ("approved", "approve", "merge")
               for d in (row.get("decisions") or []))


def canonical(row):
    packet = row.get("packet") or {}
    src = packet.get("draft") or packet
    ctype = (src.get("type") or "knowledge").lower()
    ctype = ctype if ctype in TYPES else "knowledge"
    sha = row.get("candidate_sha256") or ""
    return f"kb-{ctype}-{sha[:12]}"


def entry_exists(entry_id):
    try:
        with urllib.request.urlopen(BASE + "/v1/entries/" + entry_id, timeout=15) as r:
            return r.status == 200
    except urllib.error.HTTPError:
        return False
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", required=True, type=Path)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    path = args.candidates
    rows = [json.loads(l) for l in path.open(encoding="utf-8") if l.strip()]

    changes = []
    for row in rows:
        if not approved(row):
            continue
        eid = row.get("entry_id") or canonical(row)
        if not eid:
            continue
        exists = entry_exists(eid)
        if exists is None:
            raise SystemExit("8091 不可达，无法对账")
        state = (row.get("state") or "").upper()
        if exists and (state != "ACTIVE" or row.get("entry_id") != eid):
            changes.append((row, eid, state))

    print(f"待推进 {len(changes)} 条：")
    for row, eid, state in changes:
        print(f"  {row.get('candidate_id')}  {state} -> ACTIVE  entry_id={eid}")

    if not args.apply:
        print("dry-run（加 --apply 执行）")
        return 0
    if not changes:
        return 0

    now = datetime.now(timezone.utc).isoformat()
    for row, eid, _ in changes:
        row["state"] = "ACTIVE"
        row["entry_id"] = eid
        row["updated_at"] = now

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    shutil.copy2(path, path.with_suffix(path.suffix + f".bak-reconcile-{stamp}"))
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    tmp.replace(path)
    print(f"written: {path} rows={len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
