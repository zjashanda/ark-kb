"""知识链路单页健康看板。

输出一屏可读的现状，用于替代「靠人想起来去查」。
覆盖：候选/待审/已批未入库/entries/commit/freshness/timer 状态/最近同步。

退出码：0 正常；1 有异常项（degraded / 失败 / 已批未入库）。
"""

import argparse
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

TYPES = {"knowledge", "method", "run", "bug"}
APPROVED_STATES = {"MIKA_APPROVED", "APPROVED"}
STATE_ZH = {
    "READY_FOR_MIKA": "待审",
    "MIKA_APPROVED": "已批准",
    "APPROVED": "已批准",
    "ACTIVE": "已入库",
}
TYPE_ZH = {"knowledge": "知识", "method": "方法", "run": "执行", "bug": "缺陷", "policy": "策略"}


def http_json(url, token=None, timeout=15):
    req = urllib.request.Request(url)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except Exception:
        return -1, None


def sh(args, timeout=15):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "").strip()
    except Exception:
        return ""


def load_rows(path: Path):
    rows = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def last_wins(rows):
    out = {}
    for row in rows:
        cid = row.get("candidate_id")
        if cid:
            out[cid] = row
    return out


def is_approved(row):
    state = (row.get("state") or row.get("status") or "").upper()
    if state in APPROVED_STATES:
        return True
    return any(
        str(d.get("decision", "")).lower() in ("approved", "approve", "merge")
        for d in (row.get("decisions") or [])
    )


def entry_of(row):
    packet = row.get("packet") or {}
    src = packet.get("draft") or packet
    ctype = (src.get("type") or "knowledge").lower()
    ctype = ctype if ctype in TYPES else "knowledge"
    sha = row.get("candidate_sha256") or ""
    return f"kb-{ctype}-{sha[:12]}", src, ctype


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", required=True, type=Path)
    ap.add_argument("--sync-state", type=Path)
    ap.add_argument("--kb-root", type=Path)
    ap.add_argument("--base-url", default="http://127.0.0.1:8091")
    ap.add_argument("--token-file", type=Path)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    token = None
    if args.token_file and args.token_file.exists():
        token = args.token_file.read_text(encoding="ascii", errors="replace").strip()

    rows = load_rows(args.candidates)
    uniq = last_wins(rows)
    dup = len(rows) - len(uniq)

    by_state = {}
    for r in uniq.values():
        s = (r.get("state") or r.get("status") or "?").upper()
        by_state[s] = by_state.get(s, 0) + 1

    approved = {cid: r for cid, r in uniq.items() if is_approved(r)}
    pending = {cid: r for cid, r in uniq.items() if cid not in approved}

    code, health = http_json(args.base_url.rstrip("/") + "/healthz")
    health = health if isinstance(health, dict) else {}

    missing, checked = [], 0
    for cid, row in approved.items():
        eid, src, ctype = entry_of(row)
        code_e, _ = http_json(args.base_url.rstrip("/") + "/v1/entries/" + eid, token=token)
        checked += 1
        if code_e != 200:
            missing.append((eid, src.get("title") or ""))

    timer_state = sh(["systemctl", "--user", "is-active", "noahsark-knowledge-sync.timer"])
    timer_next = sh(["systemctl", "--user", "list-timers", "noahsark-knowledge-sync.timer", "--no-pager"])
    timer_next_line = timer_next.splitlines()[1].strip() if len(timer_next.splitlines()) > 1 else "n/a"

    sync_state = {}
    if args.sync_state and args.sync_state.exists():
        try:
            sync_state = json.loads(args.sync_state.read_text(encoding="utf-8"))
        except Exception:
            sync_state = {}

    head = sh(["git", "-C", str(args.kb_root), "rev-parse", "--short", "HEAD"]) if args.kb_root else ""

    type_counts = {}
    for r in uniq.values():
        t = ((r.get("packet") or {}).get("type") or "?").lower()
        type_counts[t] = type_counts.get(t, 0) + 1

    anomalies = []
    if health.get("freshness") != "fresh":
        anomalies.append(f"freshness={health.get('freshness')}")
    if health.get("degraded"):
        anomalies.append(f"degraded={health.get('degraded')}")
    if missing:
        anomalies.append(f"已批准未入库 {len(missing)} 条")
    if timer_state != "active":
        anomalies.append(f"sync timer={timer_state or 'unknown'}")
    if dup:
        anomalies.append(f"候选重复行 {dup} 行")

    payload = {
        "ok": not anomalies,
        "candidates": {"rows": len(rows), "unique": len(uniq), "duplicates": dup},
        "states": by_state,
        "types": type_counts,
        "approved": len(approved),
        "pending": len(pending),
        "approved_missing": [{"entry_id": e, "title": t} for e, t in missing],
        "health": {
            "entries": health.get("entries"),
            "commit": health.get("commit"),
            "freshness": health.get("freshness"),
            "degraded": health.get("degraded"),
            "status": health.get("status"),
        },
        "sync": {
            "last_success_at": sync_state.get("last_success_at"),
            "consecutive_failures": sync_state.get("consecutive_failures"),
            "pulls": sync_state.get("pulls"),
            "mirror_head": head,
        },
        "timer": {"state": timer_state, "next": timer_next_line},
        "anomalies": anomalies,
    }

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if not anomalies else 1

    def table(d, base=0):
        for k, v in d.items():
            label = TYPE_ZH.get(k, STATE_ZH.get(k, k))
            print(f"{' ' * base}{label}: {v}")

    print("=" * 62)
    print(" 知识链路健康看板")
    print("=" * 62)
    print(f"候选      总行 {len(rows)} / 唯一 {len(uniq)} / 重复 {dup}")
    print("状态      " + "  ".join(f"{STATE_ZH.get(k, k)}={v}" for k, v in sorted(by_state.items())))
    print("类型      " + "  ".join(f"{TYPE_ZH.get(k, k)}={v}" for k, v in sorted(type_counts.items())))
    print(f"待审      {len(pending)} 条")
    print(f"已批准    {len(approved)} 条（已入库 {checked - len(missing)} / 未入库 {len(missing)}）")
    for eid, title in missing:
        print(f"            MISS {eid}  {title[:40]}")
    print("-" * 62)
    print(f"8091      entries={health.get('entries')}  status={health.get('status')}")
    print(f"          commit={str(health.get('commit'))[:12]}  mirror={head}")
    print(f"          freshness={health.get('freshness')}  degraded={health.get('degraded')}")
    print(f"sync      最近成功={sync_state.get('last_success_at')}  连续失败={sync_state.get('consecutive_failures')}  pulls={sync_state.get('pulls')}")
    print(f"timer     {timer_state or 'unknown'}   下一次: {timer_next_line}")
    print("-" * 62)
    print("结论      " + ("OK" if not anomalies else "异常: " + "; ".join(anomalies)))
    return 0 if not anomalies else 1


if __name__ == "__main__":
    raise SystemExit(main())
