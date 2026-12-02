"""批量入库：把所有「已批准但条目不存在」的候选一次性入库。

复用 ingest_approved.py（子进程调用），逐条容错：一条失败不影响其他。
退出码：0 全部成功或无待办；1 有失败。
"""

import argparse
import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

TYPES = {"knowledge", "method", "run", "bug"}
BASE = "http://127.0.0.1:8091"
TOOL = Path(__file__).with_name("ingest_approved.py")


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


def exists(eid):
    try:
        with urllib.request.urlopen(BASE + "/v1/entries/" + eid, timeout=15) as r:
            return r.status == 200
    except urllib.error.HTTPError:
        return False
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", required=True, type=Path)
    ap.add_argument("--kb-root", required=True, type=Path)
    ap.add_argument("--limit", type=int, default=20)
    args = ap.parse_args()

    rows = {}
    with args.candidates.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                r = json.loads(line)
                rows[r.get("candidate_id")] = r

    todo = []
    for cid, row in rows.items():
        if not approved(row):
            continue
        eid = row.get("entry_id") or canonical(row)
        if not eid:
            continue
        state = exists(eid)
        if state is None:
            print("8091 不可达，中止", file=sys.stderr)
            return 1
        if not state:
            todo.append((cid, eid))

    print(f"待入库 {len(todo)} 条")
    if not todo:
        return 0

    failed = []
    for cid, eid in todo[: args.limit]:
        print(f"--- {cid} ({eid})")
        proc = subprocess.run(
            [sys.executable, str(TOOL),
             "--kb-root", str(args.kb_root),
             "--candidates", str(args.candidates),
             "--candidate", cid, "--merge", "--push"],
            capture_output=True, text=True,
        )
        tail = (proc.stdout or "").strip().splitlines()[-3:]
        for line in tail:
            print("   ", line)
        if proc.returncode != 0:
            failed.append(cid)
            print("    FAILED:", (proc.stderr or proc.stdout or "")[:200])

    print(f"完成：成功 {len(todo) - len(failed)} / 失败 {len(failed)}")
    if failed:
        print("失败列表:", failed)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
