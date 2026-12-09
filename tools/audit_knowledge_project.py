"""知识审核项目全面体检（只读）。

覆盖 12 类异常，输出可修复项与需人工项。
"""

import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

WS = "66f56c0f-69cd-43ef-b7c6-c582889dd600"
PROJECT = "4fc47d41-dade-429d-b55a-c7b4798d56f4"
BASE = os.environ.get("NOAHSARK_KB_URL", "http://127.0.0.1:8091")
SVC = Path(os.environ.get(
    "NOAHSARK_KNOWLEDGE_HOME",
    "/home/zhsh/workspace/services/noahsark-knowledge",
))
MIRROR = Path(os.environ.get(
    "NOAHSARK_KB_MIRROR",
    "/home/zhsh/workspace/services/noahsark-knowledge-service/work/ark-kb",
))
CANDIDATES = Path(os.environ.get(
    "NOAHSARK_KB_CANDIDATES",
    str(SVC / "data/candidates.jsonl"),
))
TYPES = {"knowledge", "method", "run", "bug"}
HEX = re.compile(r"^\s*\[([^\]]+)\]\s*([0-9a-f]{8})\b")
ENTRY_ID = re.compile(r"^kb-(knowledge|method|run|bug)-[0-9a-f]{12}$")
FIND = []


def add(sev, code, msg):
    FIND.append((sev, code, msg))


def http(url, timeout=15):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception:
        return -1, None


def cli(*a):
    r = subprocess.run(["/usr/local/bin/multica", "--workspace-id", WS, *a],
                       capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout or "", r.stderr or ""


def main():
    cands = {}
    dup_rows = 0
    for line in CANDIDATES.open(encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            if r.get("candidate_id") in cands:
                dup_rows += 1
            cands[r.get("candidate_id")] = r
    if dup_rows:
        add("WARN", "CANDIDATE_DUP_ROWS", f"候选表有 {dup_rows} 行重复登记")

    rc, out, _ = cli("issue", "list", "--project", PROJECT, "--limit", "100", "--output", "json")
    i = min([p for p in (out.find("["), out.find("{")) if p >= 0] or [0])
    data = json.loads(out[i:])
    if isinstance(data, dict):
        for k in ("issues", "items", "data", "results"):
            if isinstance(data.get(k), list):
                data = data[k]
                break
    issues = [x for x in data if isinstance(x, dict)]
    open_issues = [x for x in issues if x.get("status") not in ("done", "cancelled")]

    def eid_src(row):
        packet = row.get("packet") or {}
        src = packet.get("draft") or packet
        t = (src.get("type") or "knowledge").lower()
        t = t if t in TYPES else "knowledge"
        return f"kb-{t}-{(row.get('candidate_sha256') or '')[:12]}", src, packet

    facts = {}
    for cid, row in cands.items():
        eid, src, packet = eid_src(row)
        code, _ = http(BASE + "/v1/entries/" + eid)
        dec = row.get("decisions") or []
        rejected = any(str(d.get("decision", "")).lower() in ("rejected", "reject") for d in dec)
        state = (row.get("state") or "").upper()
        if rejected:
            fact = "REJECTED"
        elif code == 200:
            fact = "ARCHIVED"
        elif dec or state in ("MIKA_APPROVED", "APPROVED", "ACTIVE", "INDEXING", "COMMITTING"):
            fact = "APPROVED"
        else:
            fact = "READY_FOR_MIKA"
        facts[cid] = fact
        if code == -1:
            add("CRIT", "SERVICE_DOWN", "8091 不可达")
            break

    hex_seen = {}
    for issue in open_issues:
        m = HEX.match(issue.get("title") or "")
        if m:
            hex_seen.setdefault(m.group(2), []).append(issue)
        if not m and not re.match(r"^\s*\[(健康|修正|门禁|登记|质检|积压|知识提炼)", issue.get("title") or ""):
            add("WARN", "TITLE_NO_HEX",
                f"NOAH-{issue.get('number')} 标题缺 hex: {(issue.get('title') or '')[:40]}")
        if not issue.get("assignee_id"):
            add("WARN", "NO_ASSIGNEE",
                f"NOAH-{issue.get('number')} 无审批人: {(issue.get('title') or '')[:40]}")
        body = issue.get("description") or ""
        if len(body) < 400:
            add("WARN", "SHORT_BODY",
                f"NOAH-{issue.get('number')} 正文 {len(body)} 字: {(issue.get('title') or '')[:40]}")
        if m:
            h = m.group(2)
            if h not in {c[5:13] for c in cands}:
                add("WARN", "ORPHAN_ISSUE", f"NOAH-{issue.get('number')} hex={h} 无候选")

    for h, lst in hex_seen.items():
        if len(lst) > 1:
            add("WARN", "DUP_ISSUE", f"hex={h} 有 {len(lst)} 个未关闭 Issue: "
                + ", ".join(f"NOAH-{x.get('number')}" for x in lst))

    for cid, fact in facts.items():
        in_flow = fact in ("READY_FOR_MIKA", "APPROVED")
        if not in_flow:
            continue
        h = cid[5:13]
        matched = bool(hex_seen.get(h))
        if not matched:
            src = cands[cid].get("packet") or {}
            prov = src.get("provenance") or {}
            key = "/".join(str(prov.get(k)) for k in ("node", "task", "run") if prov.get(k))
            matched = any(key and key in (x.get("title") or "") for x in open_issues) or \
                      any(cid in (x.get("description") or "") for x in open_issues)
        if not matched:
            add("WARN", "CANDIDATE_NO_ISSUE", f"{cid} 处于 {fact} 但无 Issue")

    for issue in open_issues:
        m = HEX.match(issue.get("title") or "")
        if not m:
            continue
        fact = facts.get(next((c for c in cands if c[5:13] == m.group(2)), ""), None)
        want = {"READY_FOR_MIKA": "待审", "APPROVED": "已批准",
                "ARCHIVED": "已归档", "REJECTED": "已驳回"}.get(fact)
        if want and m.group(1) != want:
            add("WARN", "TAG_DRIFT", f"NOAH-{issue.get('number')} 标题={m.group(1)} 事实={want}")

    bad_entries, dup_title = [], {}
    for f in (MIRROR / "entries").glob("*/*.jsonl"):
        for line in f.open(encoding="utf-8"):
            if not line.strip():
                continue
            e = json.loads(line)
            eid = e.get("id") or ""
            if not ENTRY_ID.match(eid):
                bad_entries.append((eid, "id 格式"))
            if e.get("status") not in ("active", "pending", "stale", "superseded"):
                bad_entries.append((eid, f"status={e.get('status')}"))
            if e.get("status") == "active":
                t = (e.get("title") or "").strip()
                k = t if e.get("type") != "run" else f"{t}@{(e.get('claim') or '')[:80]}"
                if t:
                    dup_title.setdefault(k, []).append(eid)
    for eid, why in bad_entries[:10]:
        add("WARN", "BAD_ENTRY", f"{eid} {why}")
    for k, ids in dup_title.items():
        if len(ids) > 1:
            add("WARN", "DUP_ENTRY", f"{ids} 同标题 {k[:36]}")

    now = datetime.now(timezone.utc)
    for issue in open_issues:
        if issue.get("status") != "in_progress":
            continue
        ts = issue.get("last_activity_at") or issue.get("created_at")
        if not ts:
            continue
        try:
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except Exception:
            continue
        days = (now - dt).total_seconds() / 86400
        if days > 2:
            add("WARN", "STALE_IN_PROGRESS",
                f"NOAH-{issue.get('number')} in_progress {days:.1f} 天无活动")

    order = {"CRIT": 0, "WARN": 1}
    FIND.sort(key=lambda x: order.get(x[0], 9))
    print(f"候选 {len(cands)} | Issue {len(issues)}（未关闭 {len(open_issues)}）| 异常 {len(FIND)}")
    for sev, code, msg in FIND:
        print(f"  [{sev}] {code}: {msg}")
    if not FIND:
        print("  无异常")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
